ROLE_SUPER_ADMIN = "super_admin"
ROLE_ADMIN = "admin"
ROLE_OPERATOR = "operator"
ROLE_VIEWER = "viewer"
ROLE_MAINTENANCE = "maintenance"

ALL_ROLES = [ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_OPERATOR, ROLE_VIEWER, ROLE_MAINTENANCE]

REGISTERABLE_ROLES = [ROLE_VIEWER, ROLE_MAINTENANCE]

ADMIN_CREATABLE_ROLES = [ROLE_VIEWER, ROLE_OPERATOR, ROLE_MAINTENANCE]


def can_view_all_data(role: str) -> bool:
    return role in (ROLE_SUPER_ADMIN, ROLE_ADMIN, ROLE_OPERATOR)


def can_edit_any_sensor(role: str) -> bool:
    return role in (ROLE_SUPER_ADMIN, ROLE_ADMIN)


def can_manage_sensors(role: str) -> bool:
    return role != ROLE_MAINTENANCE


def is_admin(role: str) -> bool:
    return role in (ROLE_SUPER_ADMIN, ROLE_ADMIN)


def is_super_admin(role: str) -> bool:
    return role == ROLE_SUPER_ADMIN
