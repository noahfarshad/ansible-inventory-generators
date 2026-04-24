# Changelog

All notable changes to this project are documented here.

## [1.0.0] — 2026-04-23

### Added

- Initial public release. Reference implementation from a real-world enterprise VMware Aria Automation deployment.
- vSphere and HPE OneView (6.6 / 8.9 / 10.0) dynamic inventory generators. Python generator scripts live on the Ansible control node, vRO workflows trigger them via SSH. Produces INI-format Ansible inventories grouped by OS, folder path, and environment.

### Notes

- All customer-specific identifiers have been replaced with generic example values.
- Configuration files use placeholder credentials (ChangeMe!) that must be replaced with your own before use.
- Hostnames follow the *.example.com pattern and IP addresses use the RFC 5737 documentation range (192.0.2.0/24).
