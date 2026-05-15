"""
Blueprint Parser - reads campus.yaml and validates the data.
"""
import yaml
import os
import logging

logger = logging.getLogger("CampusNetCompiler.Parser")


class BlueprintParser:
    """Reads and validates the campus blueprint YAML file."""

    def __init__(self, blueprint_path):
        self.blueprint_path = blueprint_path
        self.data = {}
        self.errors = []

    def parse(self):
        """Read the YAML file, validate it, and return the data."""
        logger.info(f"Parsing blueprint: {self.blueprint_path}")

        if not os.path.exists(self.blueprint_path):
            raise FileNotFoundError(f"Blueprint not found: {self.blueprint_path}")

        with open(self.blueprint_path, "r", encoding="utf-8") as f:
            self.data = yaml.safe_load(f)

        # Validate required sections and inject defaults if missing
        if "campus" not in self.data or not self.data["campus"]:
            self.data["campus"] = {"name": "Unknown Campus", "supernet": "10.0.0.0/16"}
            self.errors.append("Missing 'campus' section - used default (10.0.0.0/16)")
        elif "supernet" not in self.data["campus"]:
            self.data["campus"]["supernet"] = "10.0.0.0/16"
            self.errors.append("Missing 'supernet' in campus - used default (10.0.0.0/16)")

        if "departments" not in self.data or self.data["departments"] is None:
            self.data["departments"] = []
            self.errors.append("Missing 'departments' section")

        if "devices" not in self.data or self.data["devices"] is None:
            self.data["devices"] = []
            self.errors.append("Missing 'devices' section")

        if "links" not in self.data or self.data["links"] is None:
            self.data["links"] = []
            self.errors.append("Missing 'links' section")

        # Validate and sanitize departments
        vlan_ids = set()
        for idx, dept in enumerate(self.data.get("departments", [])):
            if "name" not in dept:
                dept["name"] = f"Dept_{idx+1}"
                self.errors.append(f"Department {idx+1} missing 'name', used {dept['name']}")
            if "vlan_id" not in dept:
                dept["vlan_id"] = 100 + idx
                self.errors.append(f"Department '{dept['name']}' missing 'vlan_id', used {dept['vlan_id']}")
            if "users" not in dept:
                dept["users"] = 10
                self.errors.append(f"Department '{dept['name']}' missing 'users', used 10")
                
            vid = dept.get("vlan_id", 0)
            if not (1 <= vid <= 4094):
                self.errors.append(f"{dept.get('name', 'Unknown')}: VLAN {vid} out of range")
            if vid in vlan_ids:
                self.errors.append(f"Duplicate VLAN ID: {vid}")
            vlan_ids.add(vid)

        # Validate and sanitize devices
        for idx, dev in enumerate(self.data.get("devices", [])):
            if "name" not in dev:
                dev["name"] = f"Device_{idx+1}"
                self.errors.append(f"Device {idx+1} missing 'name', used {dev['name']}")
            if "type" not in dev:
                dev["type"] = "access_switch"
                self.errors.append(f"Device '{dev['name']}' missing 'type', used access_switch")

        # Validate device references in links
        device_names = {d["name"] for d in self.data.get("devices", [])}
        for idx, link in enumerate(self.data.get("links", [])):
            if "from" not in link:
                link["from"] = "Unknown1"
                self.errors.append(f"Link {idx+1} missing 'from'")
            if "to" not in link:
                link["to"] = "Unknown2"
                self.errors.append(f"Link {idx+1} missing 'to'")
                
            if link.get("from") not in device_names and link.get("from") != "Unknown1":
                self.errors.append(f"Unknown device in link: {link.get('from')}")
            if link.get("to") not in device_names and link.get("to") != "Unknown2":
                self.errors.append(f"Unknown device in link: {link.get('to')}")

        logger.info(f"Blueprint parsed with {len(self.errors)} warnings.")
        return self.data

    def get_departments(self):
        return self.data.get("departments", [])

    def get_devices(self):
        return self.data.get("devices", [])

    def get_devices_by_type(self, device_type):
        return [d for d in self.get_devices() if d.get("type") == device_type]

    def get_links(self):
        return self.data.get("links", [])

    def get_links_for_device(self, device_name):
        return [l for l in self.get_links()
                if l.get("from") == device_name or l.get("to") == device_name]

    def get_department_by_vlan(self, vlan_id):
        for dept in self.get_departments():
            if dept["vlan_id"] == vlan_id:
                return dept
        return None
