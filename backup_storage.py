"""Select the local backup directory assigned to each instance."""

import json
from pathlib import Path

from inventory import INSTANCE_ID

DEFAULT_BACKUP_ROOT = Path("/var/lib/minekuai-cold")
DEFAULT_STORAGE_CONFIG = Path("/etc/minekuai-stop/backup-storage.json")


class BackupStorage:
    def __init__(self, root, config_file=None):
        self.primary = root / "instances"
        self.data_root = None
        self.data_instances = set()
        if config_file is None and root == DEFAULT_BACKUP_ROOT:
            config_file = DEFAULT_STORAGE_CONFIG
        if config_file is None:
            return
        try:
            config = json.loads(config_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        if not isinstance(config, dict) or not isinstance(config.get("data_root"), str):
            raise ValueError("备份分盘配置无效")
        data_root = Path(config["data_root"])
        instances = config.get("data_instances")
        if (not data_root.is_absolute() or data_root == data_root.parent or data_root == root
                or data_root.resolve() != data_root or not isinstance(instances, list)
                or any(not isinstance(instance, str) or not INSTANCE_ID.fullmatch(instance) for instance in instances)):
            raise ValueError("备份分盘配置无效")
        self.data_root = data_root
        self.data_instances = set(instances)

    def mounted_data(self):
        if self.data_root is None or not self.data_root.parent.is_mount():
            return None
        instances = self.data_root / "instances"
        if instances.is_symlink():
            raise ValueError("数据盘备份目录不能是符号链接")
        return instances

    def roots(self):
        data = self.mounted_data()
        return (self.primary, data) if data is not None else (self.primary,)

    def area(self, instance):
        if instance not in self.data_instances:
            return self.primary / instance
        data = self.mounted_data()
        return data / instance if data is not None else None
