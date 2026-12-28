from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import account_views, example_views, help_views, ops_views, run_views, views
from .ratelimit import rate_limit

app_name = "nrmps"

urlpatterns = [
    path("", views.index, name="index"),
    path("healthz", views.healthz, name="healthz"),
    path("robots.txt", views.robots_txt, name="robots_txt"),
    path("sitemap.xml", views.sitemap_xml, name="sitemap"),
    path("favicon.ico", views.favicon, name="favicon"),
    path("csp-report/", views.csp_report, name="csp_report"),
    # Auth routes
    path("login/", auth_views.LoginView.as_view(template_name="registration/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("signup/", account_views.signup, name="signup"),
    path(
        "account/password/",
        auth_views.PasswordChangeView.as_view(
            template_name="registration/password_change_form.html",
            success_url=reverse_lazy("nrmps:password_change_done"),
        ),
        name="password_change",
    ),
    path(
        "account/password/done/",
        auth_views.PasswordChangeDoneView.as_view(template_name="registration/password_change_done.html"),
        name="password_change_done",
    ),
    path(
        "account/password/reset/",
        rate_limit("password_reset", by="ip")(
            auth_views.PasswordResetView.as_view(
                template_name="registration/password_reset_form.html",
                email_template_name="registration/password_reset_email.txt",
                subject_template_name="registration/password_reset_subject.txt",
                success_url=reverse_lazy("nrmps:password_reset_done"),
            )
        ),
        name="password_reset",
    ),
    path(
        "account/password/reset/sent/",
        auth_views.PasswordResetDoneView.as_view(template_name="registration/password_reset_done.html"),
        name="password_reset_done",
    ),
    path(
        "account/password/reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="registration/password_reset_confirm.html",
            success_url=reverse_lazy("nrmps:password_reset_complete"),
        ),
        name="password_reset_confirm",
    ),
    path(
        "account/password/reset/complete/",
        auth_views.PasswordResetCompleteView.as_view(template_name="registration/password_reset_complete.html"),
        name="password_reset_complete",
    ),
    # Account
    path("account/", account_views.account, name="account"),
    path("account/edit/", account_views.account_edit, name="account_edit"),
    path("account/verify/<str:token>/", account_views.verify_email, name="verify_email"),
    path("account/verify-again/", account_views.resend_verification, name="resend_verification"),
    path("account/export/", account_views.account_export, name="account_export"),
    path("account/delete/", account_views.account_delete, name="account_delete"),
    # Pages
    path("contact/", views.contact, name="contact"),
    path("privacy/", views.privacy, name="privacy"),
    path("terms/", views.terms, name="terms"),
    path("help/", help_views.help_index, name="help"),
    path("help/developer/", help_views.developer_reference, name="developer_reference"),
    path("help/search/", help_views.help_search, name="help_search"),
    path("help/<slug:slug>/", help_views.help_page, name="help_page"),
    path("ops/", ops_views.ops, name="ops"),
    path("documentation/", help_views.documentation_redirect, name="documentation"),
    # Saved example runs, for everyone (nrmps.examples)
    path("examples/", example_views.examples, name="examples"),
    path("examples/<slug:slug>/", example_views.example_detail, name="example_detail"),
    path("examples/<slug:slug>/population/", example_views.example_population, name="example_population"),
    path("examples/<slug:slug>/before-interviews/", example_views.example_pre_interview, name="example_pre_interview"),
    path("examples/<slug:slug>/applications/", example_views.example_applications, name="example_applications"),
    path("examples/<slug:slug>/match/", example_views.example_match, name="example_match"),
    path("examples/<slug:slug>/groups/", example_views.example_groups, name="example_groups"),
    path("examples/<slug:slug>/applicants/", example_views.example_applicants, name="example_applicants"),
    path("examples/<slug:slug>/applicants/<int:index>/", example_views.example_applicant, name="example_applicant"),
    path("examples/<slug:slug>/programs/", example_views.example_programs, name="example_programs"),
    path("examples/<slug:slug>/programs/<int:index>/", example_views.example_program, name="example_program"),
    path("examples/<slug:slug>/download/<str:name>", example_views.example_download, name="example_download"),
    # Two runs side by side
    path("compare/", run_views.compare, name="compare"),
    path("compare/wait/", run_views.compare_wait, name="compare_wait"),
    path("compare/same-seed/", run_views.compare_rerun, name="compare_rerun"),
    # Simulations
    path("demo/", views.demo, name="demo"),
    path("simulations/", views.simulation_list, name="simulation_list"),
    path("simulations/new/", views.simulation_create, name="simulation_create"),
    path("simulations/<int:pk>/", views.simulation_manage, name="simulation_manage"),
    path("simulations/<int:pk>/delete/", views.simulation_delete, name="simulation_delete"),
    path("simulations/<int:pk>/duplicate/", views.simulation_duplicate, name="simulation_duplicate"),
    path("simulations/<int:pk>/parameters.json", views.params_export, name="params_export"),
    path("simulations/<int:pk>/parameters/import/", views.params_import, name="params_import"),
    path("presets/<int:preset_id>/delete/", views.preset_delete, name="preset_delete"),
    path("simulations/<int:pk>/upload/<str:side>/", views.population_upload, name="population_upload"),
    path(
        "simulations/<int:pk>/upload/<str:side>/remove/",
        views.population_upload_remove,
        name="population_upload_remove",
    ),
    # Runs
    path("simulations/<int:pk>/parameters/preview/", views.params_preview, name="params_preview"),
    path("simulations/<int:pk>/runs/", views.run_start, name="run_start"),
    path("simulations/<int:pk>/runs/status/", views.run_status, name="run_status"),
    path("simulations/<int:pk>/runs/<int:number>/", run_views.run_detail, name="run_detail"),
    path("simulations/<int:pk>/runs/<int:number>/delete/", run_views.run_delete, name="run_delete"),
    path("simulations/<int:pk>/runs/<int:number>/progress/", run_views.run_progress, name="run_progress"),
    path("simulations/<int:pk>/runs/<int:number>/population/", run_views.run_population, name="run_population"),
    path(
        "simulations/<int:pk>/runs/<int:number>/before-interviews/",
        run_views.run_pre_interview,
        name="run_pre_interview",
    ),
    path("simulations/<int:pk>/runs/<int:number>/applications/", run_views.run_applications, name="run_applications"),
    path("simulations/<int:pk>/runs/<int:number>/match/", run_views.run_match, name="run_match"),
    path("simulations/<int:pk>/runs/<int:number>/groups/", run_views.run_groups, name="run_groups"),
    path("simulations/<int:pk>/runs/<int:number>/applicants/", run_views.run_applicants, name="run_applicants"),
    path(
        "simulations/<int:pk>/runs/<int:number>/applicants/<int:index>/",
        run_views.run_applicant,
        name="run_applicant",
    ),
    path("simulations/<int:pk>/runs/<int:number>/programs/", run_views.run_programs, name="run_programs"),
    path("simulations/<int:pk>/runs/<int:number>/programs/<int:index>/", run_views.run_program, name="run_program"),
    path(
        "simulations/<int:pk>/runs/<int:number>/download/<str:name>",
        run_views.run_download,
        name="run_download",
    ),
]
