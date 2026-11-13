"""Pure tests for the vision and calibrated-localization boundaries."""

import unittest

from dofbot_sorting.localization import Calibration, Localizer, LocalizationError
from dofbot_sorting.preprocess import LetterboxTransform, PreprocessError, prepare_image, rectify_image



class PreprocessAndLocalizationTests(unittest.TestCase):
    def test_perspective_warp_uses_raw_to_calibration_direction_and_size(self):
        import numpy as np

        image = np.zeros((5, 5, 3), np.uint8)
        image[2, 2] = (0, 0, 255)
        # (2,2) maps to (2,1): x'=2x/(1+.5x), y'=y/(1+.5x).
        matrix = ((2, 0, 0), (0, 1, 0), (.5, 0, 1))
        warped = rectify_image(image, matrix, (7, 4))
        self.assertEqual(warped.shape, (4, 7, 3))
        np.testing.assert_array_equal(warped[1, 2], [0, 0, 255])

    def test_real_letterbox_uses_integer_padding_rgb_nchw_and_exact_inverse(self):
        import numpy as np

        image = np.full((3, 5, 3), (0, 128, 255), dtype=np.uint8)
        prepared = prepare_image(image, (8, 8))
        self.assertEqual(prepared.data.shape, (1, 3, 8, 8))
        self.assertEqual(prepared.data.dtype, np.float32)
        np.testing.assert_allclose(prepared.data[0, :, 1, 0], [1, 128 / 255, 0])
        np.testing.assert_allclose(prepared.data[0, :, 0, 0], [114 / 255] * 3)
        self.assertEqual(prepared.transform.source_to_model_point(5, 3), (8, 6))
        self.assertEqual(prepared.transform.model_to_image_bbox((0, 1, 8, 6)), (0, 0, 5, 3))

    def test_letterbox_inverse_restores_a_model_box_to_source_pixels(self):
        transform = LetterboxTransform.from_sizes(640, 480, 640, 640)

        self.assertEqual(
            transform.model_to_image_bbox((160, 200, 320, 360)),
            (160, 120, 320, 280),
        )

    def test_letterbox_rejects_nonfinite_or_nonpositive_geometry(self):
        with self.assertRaises(PreprocessError):
            LetterboxTransform.from_sizes(640, 0, 640, 640)

        transform = LetterboxTransform.from_sizes(640, 480, 640, 640)
        with self.assertRaises(PreprocessError):
            transform.model_to_image_bbox((160, float("nan"), 320, 360))
        with self.assertRaises(PreprocessError):
            transform.model_to_image_bbox((160, 200, 160, 360))
        with self.assertRaises(PreprocessError):
            transform.model_to_image_bbox((1e20, 100, 2e20, 200))
        # Keep the original center; Localizer rejects this individual candidate.
        self.assertEqual(transform.model_to_image_bbox((-10, 100, 30, 140)),
                         (-10, 20, 30, 60))

    def test_localizer_maps_pixel_center_to_base_millimetres(self):
        calibration = Calibration(
            image_space="camera-640x480",
            homography=((2.0, 0.0, 0.0), (0.0, 3.0, 0.0), (0.0, 0.0, 1.0)),
            workspace_mm=(0.0, 2000.0, 0.0, 2000.0),
            z_mm=45.0, image_size=(640, 480), version="test-v1",
        )

        point = Localizer(calibration).localize(
            (10, 20, 30, 40), image_space="camera-640x480"
        )

        self.assertEqual((point.x, point.y, point.z), (40.0, 90.0, 45.0))

    def test_localizer_applies_perspective_denominator_and_unit_scale(self):
        calibration = Calibration(
            image_space="calibrated",
            homography=(
                (2.0, 0.0, 10.0),
                (0.0, 3.0, 20.0),
                (0.01, 0.0, 1.0),
            ),
            workspace_mm=(0.0, 1000.0, 0.0, 1000.0),
            z_mm=12.5, image_size=(640, 480), version="test-v1",
            unit_scale_to_mm=10.0,
        )

        point = Localizer(calibration).localize((9, 19, 11, 21), "calibrated")

        self.assertAlmostEqual(point.x, 272.7272727273)
        self.assertAlmostEqual(point.y, 727.2727272727)
        self.assertEqual(point.z, 12.5)

    def test_localizer_rejects_mismatched_space_nonfinite_and_out_of_bounds(self):
        calibration = Calibration(
            image_space="camera-640x480",
            homography=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            workspace_mm=(0.0, 100.0, 0.0, 100.0),
            z_mm=45.0, image_size=(640, 480), version="test-v1",
        )
        localizer = Localizer(calibration)

        for bbox, image_space in (
            ((1, 2, 3, 4), "other"),
            ((float("nan"), 2, 3, 4), calibration.image_space),
            ((200, 200, 210, 210), calibration.image_space),
        ):
            with self.subTest(bbox=bbox, image_space=image_space):
                with self.assertRaises(LocalizationError):
                    localizer.localize(bbox, image_space=image_space)

        with self.assertRaises(LocalizationError):
            Calibration(
                image_space="camera-640x480",
                homography=((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
                workspace_mm=(0.0, 100.0, 0.0, 100.0),
                z_mm=45.0, image_size=(640, 480), version="test-v1",
            )

    def test_localizer_rejects_pixels_outside_calibration_and_unversioned_calibration(self):
        calibration = Calibration(
            image_space="calibrated", image_size=(640, 480), version="v1",
            homography=((1, 0, 0), (0, 1, 0), (0, 0, 1)),
            workspace_mm=(-1000, 1000, -1000, 1000), z_mm=30,
        )
        for box in ((-1, 0, 10, 10), (630, 470, 650, 490)):
            with self.assertRaises(LocalizationError):
                Localizer(calibration).localize(box, "calibrated")
        with self.assertRaises(LocalizationError):
            Calibration(image_space="calibrated", image_size=(640, 480), version="",
                        homography=((1, 0, 0), (0, 1, 0), (0, 0, 1)),
                        workspace_mm=(0, 100, 0, 100), z_mm=30)


    def test_scale_equivalent_homography_and_point_on_horizon(self):
        calibration = Calibration(
            image_space="calibrated", image_size=(640, 480), version="v1",
            homography=((1e-15, 0, 0), (0, 1e-15, 0), (0, 0, 1e-15)),
            workspace_mm=(0, 640, 0, 480), z_mm=30,
        )
        point = Localizer(calibration).localize((10, 20, 30, 40), "calibrated")
        self.assertEqual((point.x, point.y, point.z), (20, 30, 30))
        horizon = Calibration(
            image_space="calibrated", image_size=(640, 480), version="v1",
            homography=((1, 0, 0), (0, 1, 0), (1, 0, -20)),
            workspace_mm=(-1000, 1000, -1000, 1000), z_mm=30,
        )
        with self.assertRaises(LocalizationError):
            Localizer(horizon).localize((10, 20, 30, 40), "calibrated")
