from setuptools import find_packages, setup
from glob import glob


package_name = "dofbot_sorting"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    package_data={"dofbot_sorting": ["schema.sql"]},
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml", "README.md", "VISION.md", "v4l2_capture.c"]),
        ("share/" + package_name + "/config", glob("config/*.json")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    description="Known-coordinate sorting motion executor and ROS substitutes.",
    license="TODO",
    tests_require=["pytest"],
    entry_points={
        "console_scripts": [
            "dofbot_sorting = dofbot_sorting.main:main",
            "sorting_substitute = dofbot_sorting.ros_substitute:main",
            "sorting_smoke = dofbot_sorting.ros_smoke:main",
            "sorting_motion = dofbot_sorting.ros_motion:main",
            "sorting_vision = dofbot_sorting.ros_vision:main",
            "sorting_vision_check = dofbot_sorting.vision_check:main",

            "sorting_backend = dofbot_sorting.backend_cli:main",
            "sorting_coordinator = dofbot_sorting.ros_coordinator:main",
            "sorting_software = dofbot_sorting.software_runtime:main",
        ],
    },
)
