from django.urls import path

from . import views

urlpatterns = [
    path("translate", views.Translate.as_view()),
    path("books/<uuid:book_id>/ask", views.Ask.as_view()),
    path("books/<uuid:book_id>/ask/boundary", views.BoundaryView.as_view()),
    path("books/<uuid:book_id>/ask/notes", views.NotesView.as_view()),
    path("books/<uuid:book_id>/ask/turns/<uuid:turn_id>", views.TurnView.as_view()),
]
