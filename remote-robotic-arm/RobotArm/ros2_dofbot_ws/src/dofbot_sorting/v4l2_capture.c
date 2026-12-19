/* Linux V4L2 reader for continuous previews or a single freshly opened frame. */
#include <errno.h>
#include <fcntl.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

static void fail(const char *operation) {
    perror(operation);
    exit(EXIT_FAILURE);
}

static void control(int fd, unsigned long request, void *value, const char *operation) {
    int result;
    do {
        result = ioctl(fd, request, value);
    } while (result == -1 && errno == EINTR);
    if (result == -1)
        fail(operation);
}

static uint32_t dimension(const char *raw) {
    char *end;
    unsigned long value = strtoul(raw, &end, 10);
    if (*end || value == 0 || value > 8192) {
        fputs("Invalid capture dimension\n", stderr);
        exit(EXIT_FAILURE);
    }
    return (uint32_t)value;
}

int main(int argc, char **argv) {
    int one_frame = argc == 6 && strcmp(argv[5], "--one-frame") == 0;
    if (argc != 5 && !one_frame) {
        fputs("Usage: sorting-v4l2 DEVICE WIDTH HEIGHT mjpg|yuyv [--one-frame]\n", stderr);
        return EXIT_FAILURE;
    }
    int fd = open(argv[1], O_RDWR | O_CLOEXEC | O_NONBLOCK);
    if (fd < 0)
        fail("open camera");
    uint32_t width = dimension(argv[2]), height = dimension(argv[3]);
    uint32_t pixel_format = argv[4][0] == 'm' ? V4L2_PIX_FMT_MJPEG : V4L2_PIX_FMT_YUYV;
    struct v4l2_format format = { .type = V4L2_BUF_TYPE_VIDEO_CAPTURE };
    format.fmt.pix.width = width;
    format.fmt.pix.height = height;
    format.fmt.pix.pixelformat = pixel_format;
    format.fmt.pix.field = V4L2_FIELD_NONE;
    control(fd, VIDIOC_S_FMT, &format, "select capture format");
    if (format.fmt.pix.width != width || format.fmt.pix.height != height ||
        format.fmt.pix.pixelformat != pixel_format || format.fmt.pix.field != V4L2_FIELD_NONE ||
        (pixel_format == V4L2_PIX_FMT_YUYV && format.fmt.pix.bytesperline != width * 2)) {
        fputs("The camera did not accept the configured capture format\n", stderr);
        return EXIT_FAILURE;
    }

    enum { QUEUE_SIZE = 4 };
    struct v4l2_requestbuffers request = {
        .count = QUEUE_SIZE, .type = format.type, .memory = V4L2_MEMORY_MMAP,
    };
    control(fd, VIDIOC_REQBUFS, &request, "allocate camera buffers");
    if (request.count == 0 || request.count > QUEUE_SIZE) {
        fputs("Unexpected camera buffer count\n", stderr);
        return EXIT_FAILURE;
    }
    void *buffers[QUEUE_SIZE];
    size_t sizes[QUEUE_SIZE];
    for (unsigned int index = 0; index < request.count; index++) {
        struct v4l2_buffer buffer = { .index = index, .type = format.type, .memory = request.memory };
        control(fd, VIDIOC_QUERYBUF, &buffer, "query camera buffer");
        sizes[index] = buffer.length;
        buffers[index] = mmap(NULL, buffer.length, PROT_READ, MAP_SHARED, fd, buffer.m.offset);
        if (buffers[index] == MAP_FAILED)
            fail("map camera buffer");
        control(fd, VIDIOC_QBUF, &buffer, "queue camera buffer");
    }

    int type = format.type;
    control(fd, VIDIOC_STREAMON, &type, "start camera");
    struct pollfd ready = { .fd = fd, .events = POLLIN };
    for (;;) {
        int polled;
        do {
            polled = poll(&ready, 1, 2000);
        } while (polled == -1 && errno == EINTR);
        if (polled < 0)
            fail("poll camera");
        if (polled == 0 || !(ready.revents & POLLIN)) {
            fputs("Camera stopped returning frames\n", stderr);
            return EXIT_FAILURE;
        }
        struct v4l2_buffer buffer = { .type = format.type, .memory = request.memory };
        control(fd, VIDIOC_DQBUF, &buffer, "read camera buffer");
        if (buffer.index >= request.count) {
            fputs("Invalid camera buffer index\n", stderr);
            return EXIT_FAILURE;
        }
        if (buffer.bytesused > 0 && buffer.bytesused <= sizes[buffer.index] &&
            !(buffer.flags & V4L2_BUF_FLAG_ERROR)) {
            uint64_t timestamp = (uint64_t)buffer.timestamp.tv_sec * 1000000000ULL +
                                 (uint64_t)buffer.timestamp.tv_usec * 1000ULL;
            /* Local Linux native endian protocol: timestamp, flags, sequence, byte count. */
            uint32_t header[3] = {buffer.flags, buffer.sequence, buffer.bytesused};
            if (fwrite(&timestamp, sizeof(timestamp), 1, stdout) != 1 ||
                fwrite(header, sizeof(header), 1, stdout) != 1 ||
                fwrite(buffers[buffer.index], 1, buffer.bytesused, stdout) != buffer.bytesused ||
                fflush(stdout) != 0)
                return EXIT_FAILURE;
            if (one_frame) {
                control(fd, VIDIOC_STREAMOFF, &type, "stop camera");
                close(fd);
                return EXIT_SUCCESS;
            }
        }
        control(fd, VIDIOC_QBUF, &buffer, "return camera buffer");
    }
}
