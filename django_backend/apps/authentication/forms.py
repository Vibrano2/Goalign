"""Forms for staff-only account flows."""
from django.contrib.auth.forms import PasswordResetForm


class StaffPasswordResetForm(PasswordResetForm):
    """Password reset restricted to staff accounts.

    The superadmin (gadwaytech) and the regular admin
    (admin@goaling.us) share the admin@goaling.us mailbox. The stock
    form emails a reset link for every active account matching the
    address, which would also expose a reset link for the non-staff
    admin account. This flow exists for locked-out operators, so only
    staff users ever receive a link.
    """

    def get_users(self, email):
        return (
            user for user in super().get_users(email)
            if user.is_staff
        )
