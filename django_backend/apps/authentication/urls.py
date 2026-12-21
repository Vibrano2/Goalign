from django.urls import path
from .views import (
    CurrentUserView,
    LoginView,
    LogoutView,
    RefreshView,
    RegisterView,
    SyncUserView,
)

urlpatterns = [
    path('register', RegisterView.as_view(), name='auth_register'),
    path('register/', RegisterView.as_view(), name='auth_register_slash'),
    path('login', LoginView.as_view(), name='auth_login'),
    path('login/', LoginView.as_view(), name='auth_login_slash'),
    path('refresh', RefreshView.as_view(), name='auth_refresh'),
    path('refresh/', RefreshView.as_view(), name='auth_refresh_slash'),
    path('logout', LogoutView.as_view(), name='auth_logout'),
    path('logout/', LogoutView.as_view(), name='auth_logout_slash'),
    path('sync', SyncUserView.as_view(), name='auth_sync'),
    path('sync/', SyncUserView.as_view(), name='auth_sync_slash'),
    path('me', CurrentUserView.as_view(), name='auth_me'),
    path('me/', CurrentUserView.as_view(), name='auth_me_slash'),
]
