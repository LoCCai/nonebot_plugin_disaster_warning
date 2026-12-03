from pathlib import Path

from setuptools import find_namespace_packages, setup

name = "nonebot_plugin_disaster_warning"
subpackages = find_namespace_packages(include=["core", "core.*", "utils", "utils.*", "plugin", "plugin.*", "nb2", "nb2.*"])
setup(
    packages=[name, *(f"{name}.{sub}" for sub in subpackages)],
    package_dir={name: "."},
    package_data={name: ["_conf_schema.json", "metadata.yaml", "logo.png", *(
        path.as_posix() for folder in ("admin", "resources")
        for path in sorted(Path(folder).rglob("*")) if path.is_file()
    )]},
    include_package_data=True,
)
