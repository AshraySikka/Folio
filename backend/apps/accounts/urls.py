from django.urls import path

from . import views

urlpatterns = [
    path("session", views.Session.as_view()),
    path("account", views.Account.as_view()),
    path("account/export", views.AccountExport.as_view()),
]
