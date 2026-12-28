from django.urls import path

from . import views

urlpatterns = [
    path("sync", views.Sync.as_view()),
    path("words", views.Words.as_view()),
    path("stats", views.Stats.as_view()),
    path("books/<uuid:book_id>/marks", views.Marks.as_view()),
]
