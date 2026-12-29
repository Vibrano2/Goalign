from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path, include, reverse_lazy
from django.http import JsonResponse
from apps.authentication.forms import StaffPasswordResetForm
from config.admin_site import super_admin_site

def health_check(request):
    return JsonResponse({'status': 'ok'})

# Synchronize all autodiscovered model admins into super_admin_site
admin.autodiscover()
for model, model_admin in admin.site._registry.items():
    model_admin.admin_site = super_admin_site
    super_admin_site._registry[model] = model_admin

from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', super_admin_site.urls),
    # Staff/superadmin password reset. The admin site only provides
    # password change for signed-in users, so reset-by-email lives
    # here with the standard auth view names the reset email reverses.
    path(
        'accounts/password-reset/',
        auth_views.PasswordResetView.as_view(
            form_class=StaffPasswordResetForm,
            template_name='registration/password_reset_form.html',
            email_template_name='registration/password_reset_email.html',
            subject_template_name='registration/password_reset_subject.txt',
            success_url=reverse_lazy('password_reset_done'),
        ),
        name='password_reset',
    ),
    path(
        'accounts/password-reset/done/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='registration/password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'accounts/reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='registration/password_reset_confirm.html',
            success_url=reverse_lazy('password_reset_complete'),
        ),
        name='password_reset_confirm',
    ),
    path(
        'accounts/reset/done/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='registration/password_reset_complete.html',
        ),
        name='password_reset_complete',
    ),
    path('api/health', health_check, name='health_check'),
    path('api/health/', health_check, name='health_check_slash'),
    path('api/auth/', include('apps.authentication.urls')),
    path('api/wallet/', include('apps.wallets.urls')),
    path('api/', include('apps.payments.urls')),
    path('api/', include('apps.trading.urls')),
]

urlpatterns += static(settings.STATIC_URL, document_root=settings.BASE_DIR / 'static')


