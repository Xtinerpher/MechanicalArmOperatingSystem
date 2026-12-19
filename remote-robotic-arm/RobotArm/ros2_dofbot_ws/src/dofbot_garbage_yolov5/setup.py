from glob import glob

from setuptools import find_packages, setup

package_name = "dofbot_garbage_yolov5"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=("test", "test.*")),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        ("share/" + package_name + "/config", glob("config/*")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="drowned-fish396",
    maintainer_email="drowned-fish396@users.noreply.github.com",
    description="Course task 17: YOLOv5 arbitrary-position block sorting",
    license="Apache-2.0",
    tests_require=["pytest"],
    entry_points={"console_scripts": ["main = dofbot_garbage_yolov5.main:main"]},
)
