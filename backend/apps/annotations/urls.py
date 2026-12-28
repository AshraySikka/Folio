from django.urls import path

from . import views

urlpatterns = [
    path("clippings", views.Clippings.as_view()),
    path("books/<uuid:book_id>/notes.md", views.NotesMarkdown.as_view()),
]
