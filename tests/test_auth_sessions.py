import os
import time
import unittest
from datetime import UTC, date, datetime, time as time_of_day, timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from werkzeug.datastructures import FileStorage
from pywebpush import WebPushException
from werkzeug.security import check_password_hash, generate_password_hash

os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["DATABASE_URL"] = "sqlite://"

from app import ASSET_VERSION, app
from models import (
    Event,
    EventReservation,
    Lab,
    LabReservation,
    LabSlot,
    Notification,
    PendingSignup,
    PasswordReset,
    Profile,
    PushSubscription,
    StarredEvent,
    db,
    utc_now,
)
from services.push_notifications import send_push_notification
from services.reminders import process_reminders
from services.image_storage import delete_image, save_image
from services.password_reset_email import (
    GMAIL_SMTP_PORT,
    GMAIL_SMTP_SERVER,
    OUTLOOK_SMTP_PORT,
    OUTLOOK_SMTP_SERVER,
    send_password_reset_email,
)


class AuthenticationSessionTests(unittest.TestCase):
    def setUp(self):
        app.config.update(
            TESTING=True,
            SECRET_KEY="test-secret-key",
            MAIL_EMAIL="student-hub@outlook.com",
            MAIL_APP_PASSWORD="test-mail-app-password",
            CRON_SECRET=None,
        )
        with app.app_context():
            db.drop_all()
            db.create_all()
            db.session.add(
                Profile(
                    id=1,
                    name="Test Student",
                    primary_email="student@example.com",
                    password_hash=generate_password_hash("password123"),
                    department="Testing",
                )
            )
            db.session.commit()

    def tearDown(self):
        with app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()

    @staticmethod
    def login(client, password="password123", email="student@example.com"):
        client.get("/login")
        with client.session_transaction() as auth_session:
            csrf = auth_session["_csrf_token"]
        return client.post(
            "/login",
            data={"email": email, "password": password, "_csrf_token": csrf},
        )

    @staticmethod
    def csrf_token(client, path):
        client.get(path)
        with client.session_transaction() as auth_session:
            return auth_session["_csrf_token"]

    def test_home_dashboard_adapts_to_each_account_role(self):
        role_profiles = [
            Profile(
                name="Test TA",
                primary_email="ta@example.com",
                password_hash=generate_password_hash("password123"),
                role="ta:CSE",
                department="CSE",
            ),
            Profile(
                name="Test Event Manager",
                primary_email="manager@example.com",
                password_hash=generate_password_hash("password123"),
                role="event_manager",
                department="CSE",
            ),
            Profile(
                name="Test Admin",
                primary_email="admin@example.com",
                password_hash=generate_password_hash("password123"),
                role="admin",
                department="CSE",
            ),
        ]
        with app.app_context():
            db.session.add_all(role_profiles)
            db.session.commit()
            ta = Profile.query.filter_by(primary_email="ta@example.com").one()
            student = Profile.query.filter_by(primary_email="student@example.com").one()
            lab = Lab(
                name="Computer Systems Lab",
                department="CSE",
                capacity=20,
                room="C-304",
            )
            event = Event(
                event_name="Embedded Systems Workshop",
                organizer="Student Hub",
                location="Main Hall",
                date=date.today(),
                start_time=time_of_day(10, 0),
                end_time=time_of_day(12, 0),
                capacity=2,
                category="Workshop",
            )
            db.session.add_all([lab, event])
            db.session.flush()
            slot = LabSlot(
                lab_id=lab.id,
                date=date.today(),
                start_time=time_of_day(8, 0),
                end_time=time_of_day(10, 0),
                capacity=2,
            )
            db.session.add(slot)
            db.session.flush()
            db.session.add_all(
                [
                    LabReservation(profile_id=ta.id, slot_id=slot.id),
                    EventReservation(profile_id=student.id, event_id=event.id),
                ]
            )
            db.session.commit()

        dashboards = [
            ("student@example.com", b"Student Portal", b"Your Upcoming Schedule"),
            ("ta@example.com", b"CSE Lab Supervisor", b"Upcoming Department Lab Sessions"),
            ("manager@example.com", b"Event Organizer", b"Upcoming Managed Events"),
            ("admin@example.com", b"System Administration", b"Recent Campus Activity"),
        ]
        for email, role_tag, workspace_title in dashboards:
            with self.subTest(role=email):
                client = app.test_client()
                self.login(client, email=email)
                response = client.get("/home")
                self.assertEqual(response.status_code, 200)
                self.assertIn(role_tag, response.data)
                self.assertIn(workspace_title, response.data)
                if email == "ta@example.com":
                    self.assertIn(b"1 / 2 booked", response.data)
                elif email == "manager@example.com":
                    self.assertIn(b"1 / 2 registered", response.data)
                elif email == "admin@example.com":
                    self.assertIn(b"1 lab booking", response.data)

    def test_authenticated_pages_render_current_users_notification_overlay(self):
        with app.app_context():
            other_profile = Profile(
                id=2,
                name="Other Student",
                primary_email="other-student@example.com",
                password_hash=generate_password_hash("password123"),
                department="Testing",
            )
            db.session.add_all(
                [
                    other_profile,
                    Notification(
                        profile_id=1,
                        title="Your new notification",
                        description="A notification for the signed-in student.",
                        url="/events",
                    ),
                    Notification(
                        profile_id=1,
                        title="Previously read notification",
                        description="This one should not affect the unread count.",
                        is_read=True,
                    ),
                    Notification(
                        profile_id=2,
                        title="Another student's notification",
                        description="This must not appear in the signed-in student's overlay.",
                    ),
                ]
            )
            db.session.commit()

        client = app.test_client()
        self.login(client)
        labs_page = client.get("/labs")

        self.assertEqual(labs_page.status_code, 200)
        self.assertIn(b'id="notification-overlay"', labs_page.data)
        self.assertIn(b"Your new notification", labs_page.data)
        self.assertNotIn(b"Another student's notification", labs_page.data)
        self.assertRegex(
            labs_page.data.decode(),
            r'id="notificationBellUnreadCount"[^>]*>1</span>',
        )
        self.assertIn(b"Mark all as read", labs_page.data)
        self.assertIn(b"Enable push notifications", labs_page.data)

        home_page = client.get("/home")
        self.assertIn(b'class="dashboard-panel notification-panel"', home_page.data)
        self.assertIn(b"Your new notification", home_page.data)

    def test_password_is_stored_as_a_hash(self):
        with app.app_context():
            profile = db.session.get(Profile, 1)
            self.assertNotEqual(profile.password_hash, "password123")
            self.assertTrue(check_password_hash(profile.password_hash, "password123"))

    def test_push_subscription_routes_save_and_remove_current_user_endpoint(self):
        client = app.test_client()
        self.login(client)
        csrf = self.csrf_token(client, "/profile/")
        subscription = {
            "endpoint": "https://push.example.test/subscription",
            "keys": {"p256dh": "p256dh-key", "auth": "auth-key"},
        }

        response = client.post(
            "/notifications/push/subscribe",
            json=subscription,
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(response.status_code, 201)
        with app.app_context():
            saved = PushSubscription.query.filter_by(profile_id=1).one()
            self.assertEqual(saved.endpoint, subscription["endpoint"])

        subscription["keys"]["p256dh"] = "updated-p256dh"
        response = client.post(
            "/notifications/push/subscribe",
            json=subscription,
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(response.status_code, 200)
        with app.app_context():
            self.assertEqual(PushSubscription.query.filter_by(profile_id=1).count(), 1)
            self.assertEqual(
                PushSubscription.query.filter_by(profile_id=1).one().p256dh,
                "updated-p256dh",
            )

        response = client.post(
            "/notifications/push/unsubscribe",
            json={"endpoint": subscription["endpoint"]},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(response.status_code, 200)
        with app.app_context():
            self.assertEqual(PushSubscription.query.filter_by(profile_id=1).count(), 0)

        response = client.post(
            "/notifications/push/subscribe",
            json=subscription,
        )
        self.assertEqual(response.status_code, 400)

    def test_cloudinary_image_upload_and_delete_calls(self):
        credentials = {
            "CLOUDINARY_CLOUD_NAME": "student-hub",
            "CLOUDINARY_API_KEY": "api-key",
            "CLOUDINARY_API_SECRET": "api-secret",
        }
        photo = FileStorage(
            stream=BytesIO(b"PNG image data"),
            filename="photo.png",
            content_type="image/png",
        )

        with patch.dict(os.environ, credentials, clear=False), patch(
            "services.image_storage.uploader.upload",
            return_value={
                "secure_url": "https://res.cloudinary.com/student-hub/image/upload/v123/student-hub/profiles/photo.png",
                "public_id": "student-hub/profiles/photo",
            },
        ) as upload:
            with app.app_context():
                image_url = save_image(photo, "profiles")

        self.assertEqual(
            image_url,
            "https://res.cloudinary.com/student-hub/image/upload/v123/student-hub/profiles/photo.png",
        )
        upload.assert_called_once()
        upload_kwargs = upload.call_args.kwargs
        self.assertEqual(upload_kwargs["folder"], "student-hub/profiles")
        self.assertEqual(upload_kwargs["quality"], "auto")
        self.assertEqual(upload_kwargs["fetch_format"], "auto")

        with patch.dict(os.environ, credentials, clear=False), patch(
            "services.image_storage.uploader.destroy",
            return_value={"result": "ok"},
        ) as destroy:
            with app.app_context():
                deleted = delete_image(image_url)

        self.assertTrue(deleted)
        destroy.assert_called_once_with(
            "student-hub/profiles/photo",
            invalidate=True,
        )

    def test_push_delivery_removes_gone_subscription(self):
        with app.app_context():
            db.session.add(
                PushSubscription(
                    profile_id=1,
                    endpoint="https://push.example.test/gone",
                    p256dh="p256dh-key",
                    auth="auth-key",
                )
            )
            db.session.commit()
            app.config.update(
                VAPID_PRIVATE_KEY="test-private-key",
                VAPID_CLAIMS_EMAIL="push@example.com",
            )

        with patch(
            "services.push_notifications.webpush",
            side_effect=WebPushException(
                "Gone",
                response=Mock(status_code=410),
            ),
        ):
            with app.app_context():
                sent = send_push_notification(
                    1,
                    "Test notification",
                    "Push body",
                    "/home",
                )
                self.assertEqual(sent, 0)
                self.assertEqual(PushSubscription.query.filter_by(profile_id=1).count(), 0)

    def test_push_profile_control_and_root_service_worker_are_served(self):
        app.config["VAPID_PUBLIC_KEY"] = "test-public-key"
        client = app.test_client()
        self.login(client)

        profile_page = client.get("/profile/")
        self.assertEqual(profile_page.status_code, 200)
        self.assertIn(b'link rel="manifest"', profile_page.data)
        self.assertIn(b'id="push-notifications"', profile_page.data)
        self.assertIn(b'data-vapid-public-key="test-public-key"', profile_page.data)
        self.assertIn(b'id="push-toggle"', profile_page.data)
        self.assertIn(b"app/js/push-notifications.js", profile_page.data)

        service_worker = client.get("/sw.js")
        self.assertEqual(service_worker.status_code, 200)
        self.assertEqual(service_worker.headers["Service-Worker-Allowed"], "/")
        self.assertIn(b"addEventListener(\"push\"", service_worker.data)
        service_worker.close()

        manifest = client.get("/static/manifest.json")
        self.assertEqual(manifest.status_code, 200)
        self.assertIn(b'"scope": "/"', manifest.data)
        manifest.close()

    def test_signup_verifies_email_before_creating_student_account(self):
        client = app.test_client()
        login_page = client.get("/login")
        self.assertNotIn(b"Continue with Outlook", login_page.data)
        self.assertIn(b"Sign up", login_page.data)
        self.assertIn(b'class="password-toggle"', login_page.data)
        self.assertIn(b'aria-pressed="false"', login_page.data)
        self.assertIn(b"/static/app/js/login.js", login_page.data)
        login_script_response = client.get("/static/app/js/login.js")
        self.assertEqual(login_script_response.status_code, 200)
        login_script_response.close()

        signup_page = client.get("/signup")
        self.assertEqual(signup_page.status_code, 200)
        self.assertIn(b"app/js/signup.js", signup_page.data)
        self.assertIn(b'id="signup-password-error" role="alert" hidden', signup_page.data)
        self.assertIn(b'name="password" type="password"', signup_page.data)
        self.assertIn(
            b"Department and University ID cannot be edited after signup.",
            signup_page.data,
        )
        self.assertIn(b"contact an administrator", signup_page.data)
        csrf = self.csrf_token(client, "/signup")
        signup_data = {
            "_csrf_token": csrf,
            "name": "New Student",
            "email": "new.student@alexu.edu.eg",
            "password": "Student123!",
            "department": "CSE",
            "student_id": "S12345",
        }
        with patch("routes.auth_pages.send_signup_verification_email") as send_email:
            response = client.post("/signup", data=signup_data)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/signup/verify")
        recipient, otp = send_email.call_args.args
        self.assertEqual(recipient, "new.student@alexu.edu.eg")
        self.assertEqual(len(otp), 6)

        with app.app_context():
            self.assertIsNone(
                Profile.query.filter_by(
                    primary_email="new.student@alexu.edu.eg"
                ).first()
            )
            pending = PendingSignup.query.filter_by(
                email="new.student@alexu.edu.eg"
            ).one()
            self.assertTrue(check_password_hash(pending.code_hash, otp))
            self.assertTrue(check_password_hash(pending.password_hash, "Student123!"))

        otp_page = client.get("/signup/verify")
        self.assertEqual(otp_page.status_code, 200)
        self.assertIn(b'href="https://outlook.office.com/mail/"', otp_page.data)
        self.assertIn(b'target="_blank"', otp_page.data)
        self.assertIn(b'rel="noopener noreferrer"', otp_page.data)
        self.assertIn(b">Open Outlook</a>", otp_page.data)
        self.assertIn(b'autocomplete="one-time-code"', otp_page.data)
        self.assertIn(b'inputmode="numeric"', otp_page.data)
        self.assertIn(b"app/js/otp.js", otp_page.data)
        self.assertIn(b"Please check your Junk/Spam folder.", otp_page.data)

        response = client.post(
            "/signup/verify",
            data={"_csrf_token": csrf, "digits": list(otp)},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/home")

        with app.app_context():
            user = Profile.query.filter_by(
                primary_email="new.student@alexu.edu.eg"
            ).one()
            self.assertEqual(user.name, "New Student")
            self.assertEqual(user.department, "CSE")
            self.assertEqual(user.student_id, "S12345")
            self.assertEqual(user.role, "student")
            self.assertFalse(PendingSignup.query.filter_by(email=user.primary_email).first())
            admin = db.session.get(Profile, 1)
            admin.role = "admin"
            db.session.commit()

        admin_client = app.test_client()
        self.login(admin_client)
        roles_page = admin_client.get("/admin/roles/")
        self.assertEqual(roles_page.status_code, 200)
        self.assertIn(b"New Student", roles_page.data)
        self.assertIn(b"account-search", roles_page.data)
        self.assertIn(b"account-role-filter", roles_page.data)
        self.assertLess(
            roles_page.data.index(b'data-account-search="New Student'),
            roles_page.data.index(b'data-account-search="Test Student'),
        )

    def test_admin_can_delete_account_and_related_profile_data(self):
        with app.app_context():
            admin = db.session.get(Profile, 1)
            admin.role = "admin"
            target = Profile(
                id=2,
                name="Account to Delete",
                primary_email="delete@example.com",
                password_hash=generate_password_hash("password123"),
                department="CSE",
            )
            db.session.add(target)
            db.session.flush()
            db.session.add(
                Notification(
                    profile_id=target.id,
                    title="Test notification",
                    description="This should be removed with the account.",
                )
            )
            db.session.add(
                PushSubscription(
                    profile_id=target.id,
                    endpoint="https://push.example.test/account-delete",
                    p256dh="p256dh-key",
                    auth="auth-key",
                )
            )
            db.session.commit()

        admin_client = app.test_client()
        self.login(admin_client)
        self.csrf_token(admin_client, "/admin/roles/")
        with admin_client.session_transaction() as auth_session:
            csrf = auth_session["_csrf_token"]

        self_delete_response = admin_client.post(
            "/admin/roles/1/delete",
            data={"_csrf_token": csrf},
            follow_redirects=True,
        )
        self.assertIn(
            b"You cannot delete your own administrator account.",
            self_delete_response.data,
        )

        response = admin_client.post(
            "/admin/roles/2/delete",
            data={"_csrf_token": csrf},
        )
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            self.assertIsNone(db.session.get(Profile, 2))
            self.assertEqual(Notification.query.filter_by(profile_id=2).count(), 0)
            self.assertEqual(
                PushSubscription.query.filter_by(profile_id=2).count(),
                0,
            )

    def test_signup_rejects_non_university_email_and_invalid_department(self):
        client = app.test_client()
        csrf = self.csrf_token(client, "/signup")
        data = {
            "_csrf_token": csrf,
            "name": "New Student",
            "email": "student@example.com",
            "password": "Student123!",
            "department": "CSE",
            "student_id": "S12345",
        }

        response = client.post("/signup", data=data)
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            b"Use a valid email ending in @alexu.edu.eg",
            response.data,
        )
        self.assertIn(b'value="New Student"', response.data)
        self.assertIn(b'value="student@example.com"', response.data)
        self.assertIn(b'value="S12345"', response.data)

        data["email"] = "student@alexu.edu.eg"
        data["department"] = "not-a-department"
        with patch("routes.auth_pages.send_signup_verification_email") as send_email:
            response = client.post("/signup", data=data)
        self.assertEqual(response.status_code, 200)
        send_email.assert_not_called()
        self.assertIn(b'value="student@alexu.edu.eg"', response.data)
        self.assertIn(b'value="S12345"', response.data)
        with app.app_context():
            self.assertEqual(PendingSignup.query.count(), 0)

        data["department"] = "CSE"
        data["password"] = "weak"
        response = client.post("/signup", data=data)
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            b"Password must be at least 8 characters",
            response.data,
        )
        self.assertIn(b'value="New Student"', response.data)
        self.assertIn(b'value="student@alexu.edu.eg"', response.data)
        self.assertIn(b'<option value="CSE" selected>', response.data)
        self.assertNotIn(b'value="weak"', response.data)

        with app.app_context():
            db.session.add(
                Profile(
                    name="Existing Student",
                    primary_email="student@alexu.edu.eg",
                    password_hash=generate_password_hash("password123"),
                    department="CSE",
                )
            )
            db.session.commit()
        data["password"] = "Student123!"
        response = client.post("/signup", data=data)
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            b"An account with this email already exists.",
            response.data,
        )
        self.assertIn(b'value="student@alexu.edu.eg"', response.data)
        self.assertNotIn(b'value="Student123!"', response.data)

    def test_signup_otp_can_be_resent_after_the_cooldown(self):
        client = app.test_client()
        csrf = self.csrf_token(client, "/signup")
        with (
            patch("routes.auth_pages.send_signup_verification_email") as send_email,
            patch(
                "routes.auth_pages.secrets.randbelow",
                side_effect=[123456, 654321],
            ),
        ):
            client.post(
                "/signup",
                data={
                    "_csrf_token": csrf,
                    "name": "New Student",
                    "email": "new.student@alexu.edu.eg",
                    "password": "Student123!",
                    "department": "CSE",
                    "student_id": "S12345",
                },
            )
            first_code = send_email.call_args.args[1]

            with app.app_context():
                pending = PendingSignup.query.filter_by(
                    email="new.student@alexu.edu.eg"
                ).one()
                pending.requested_at = utc_now() - timedelta(minutes=2)
                pending.attempts = 3
                db.session.commit()

            response = client.post(
                "/signup/resend-otp",
                data={"_csrf_token": csrf},
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/signup/verify")
        self.assertEqual(send_email.call_count, 2)
        second_code = send_email.call_args.args[1]
        self.assertNotEqual(first_code, second_code)
        with app.app_context():
            pending = PendingSignup.query.filter_by(
                email="new.student@alexu.edu.eg"
            ).one()
            self.assertEqual(pending.attempts, 0)
            self.assertTrue(check_password_hash(pending.code_hash, second_code))

    def test_signup_requires_csrf_and_limits_otp_attempts(self):
        client = app.test_client()
        self.assertEqual(
            client.post(
                "/signup",
                data={
                    "name": "New Student",
                    "email": "new.student@alexu.edu.eg",
                    "password": "Student123!",
                    "department": "CSE",
                    "student_id": "S12345",
                },
            ).status_code,
            400,
        )

        csrf = self.csrf_token(client, "/signup")
        with patch("routes.auth_pages.send_signup_verification_email") as send_email:
            client.post(
                "/signup",
                data={
                    "_csrf_token": csrf,
                    "name": "New Student",
                    "email": "new.student@alexu.edu.eg",
                    "password": "Student123!",
                    "department": "CSE",
                    "student_id": "S12345",
                },
            )
        otp = send_email.call_args.args[1]
        wrong_code = "000000" if otp != "000000" else "000001"

        for _ in range(5):
            response = client.post(
                "/signup/verify",
                data={"_csrf_token": csrf, "digits": list(wrong_code)},
            )
            self.assertEqual(response.status_code, 302)

        with app.app_context():
            pending = PendingSignup.query.filter_by(
                email="new.student@alexu.edu.eg"
            ).one()
            self.assertEqual(pending.attempts, 5)
            self.assertIsNone(
                Profile.query.filter_by(
                    primary_email="new.student@alexu.edu.eg"
                ).first()
            )

    def test_second_login_invalidates_the_previous_device(self):
        first_device = app.test_client()
        second_device = app.test_client()

        self.login(first_device)
        with first_device.session_transaction() as auth_session:
            first_token = auth_session["auth_token"]
            self.assertTrue(auth_session.permanent)

        self.login(second_device)
        with second_device.session_transaction() as auth_session:
            second_token = auth_session["auth_token"]
            self.assertNotEqual(first_token, second_token)

        response = first_device.get("/events", follow_redirects=True)
        self.assertIn(b"Your session is no longer active", response.data)

    def test_logout_prevents_authenticated_pages_from_being_restored(self):
        client = app.test_client()
        self.login(client)

        protected_page = client.get("/home")
        self.assertIn("no-store", protected_page.headers["Cache-Control"])
        protected_page.close()

        csrf = self.csrf_token(client, "/")
        logout_response = client.post("/logout", data={"_csrf_token": csrf})
        self.assertEqual(logout_response.status_code, 302)
        self.assertIn("no-store", logout_response.headers["Cache-Control"])
        logout_response.close()

        back_response = client.get("/home")
        self.assertEqual(back_response.status_code, 302)
        self.assertEqual(back_response.location, "/login")
        back_response.close()

        with app.app_context():
            profile = db.session.get(Profile, 1)
            self.assertIsNone(profile.tokens)

    def test_inactive_session_expires_and_revokes_its_token(self):
        client = app.test_client()
        self.login(client)

        with client.session_transaction() as auth_session:
            auth_session["auth_last_activity"] = time.time() - 3601

        response = client.get("/home", follow_redirects=True)
        self.assertIn(b"one hour of inactivity", response.data)

        with app.app_context():
            profile = db.session.get(Profile, 1)
            self.assertIsNone(profile.tokens)

    def test_static_assets_do_not_query_the_authenticated_user(self):
        client = app.test_client()
        self.login(client)

        with patch.object(
            db.session,
            "get",
            side_effect=AssertionError("Static requests should not query profiles."),
        ):
            response = client.get("/static/app/css/labs-admin.css")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"body.labs-admin", response.data)
        response.close()

    def test_css_and_javascript_assets_are_versioned_and_revalidated(self):
        client = app.test_client()
        login_page = client.get("/login")
        self.assertIn("no-store", login_page.headers["Cache-Control"])

        for asset_path in ("app/css/login.css", "app/js/login.js"):
            asset_url = f"/static/{asset_path}?v={ASSET_VERSION}"
            self.assertIn(asset_url.encode(), login_page.data)

            asset_response = client.get(asset_url)
            self.assertEqual(asset_response.status_code, 200)
            self.assertIn("max-age=0", asset_response.headers["Cache-Control"])
            self.assertIn(
                "must-revalidate",
                asset_response.headers["Cache-Control"],
            )
            asset_response.close()

        login_page.close()

    def test_mobile_navigation_links_to_profile_page(self):
        client = app.test_client()
        self.login(client)

        page = client.get("/home")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'class="mobile-menu-toggle"', page.data)
        self.assertIn(b'id="primary-navigation"', page.data)
        self.assertIn(b'href="/home" class="nav-link active">Home</a>', page.data)
        self.assertIn(b'class="user-account-link" href="/profile/"', page.data)
        self.assertIn(b'id="notification-bell"', page.data)
        self.assertIn(b'aria-controls="notification-overlay"', page.data)
        self.assertIn(b'id="notification-push-prompt"', page.data)
        self.assertIn(b'data-subscribe-url="/notifications/push/subscribe"', page.data)
        self.assertIn(b'class="footer-links"', page.data)
        self.assertIn(b"Privacy &amp; Policy", page.data)
        self.assertIn(b"Terms of Services", page.data)
        self.assertIn(b"User Guide", page.data)
        self.assertIn(b'class="user-pill mobile-user-pill"', page.data)
        self.assertLess(
            page.data.index(b'<nav class="nav-links"'),
            page.data.index(b'class="user-pill mobile-user-pill"'),
        )
        self.assertNotIn(b"mobile-profile-option", page.data)
        self.assertIn(b"Test Student", page.data)
        self.assertIn(b'id="confirmation-modal"', page.data)
        self.assertIn(b'role="dialog"', page.data)
        self.assertIn(b'aria-modal="true"', page.data)
        self.assertIn(b"flatpickr@4.6.13/dist/flatpickr.min.css", page.data)
        self.assertIn(b"flatpickr@4.6.13/dist/flatpickr.min.js", page.data)

        script = client.get("/static/app/js/base.js")
        self.assertEqual(script.status_code, 200)
        self.assertIn(b"initializeMobileNavigation", script.data)
        self.assertIn(b"initializeConfirmationModal", script.data)
        self.assertIn(b"initializeDateTimePickers", script.data)
        self.assertIn(b"initializeSidebarDrawers", script.data)
        self.assertIn(b"disableMobile: true", script.data)
        self.assertNotIn(b"window.confirm", script.data)
        script.close()

        push_script = client.get("/static/app/js/push-notifications.js")
        self.assertEqual(push_script.status_code, 200)
        self.assertIn(b"Notification.requestPermission()", push_script.data)
        self.assertIn(b"pushManager.subscribe", push_script.data)
        self.assertIn(b"push-toggle", push_script.data)
        push_script.close()

        base_css = client.get("/static/app/css/base.css")
        self.assertEqual(base_css.status_code, 200)
        self.assertIn(b"flex-direction: column;", base_css.data)
        self.assertIn(b"display: flex;", base_css.data)
        self.assertIn(b"justify-content: flex-start;", base_css.data)
        self.assertIn(b"flex-wrap: nowrap;", base_css.data)
        self.assertIn(b"sidebar-drawer.css", page.data)
        self.assertIn(b"padding: 0.65rem 1rem;", base_css.data)
        self.assertIn(b"margin-top: auto;", base_css.data)
        self.assertIn(b"order: 2;", base_css.data)
        self.assertIn(b"flex-wrap: wrap;", base_css.data)
        self.assertIn(b"gap: 8px 24px;", base_css.data)
        self.assertIn(b"min-height: 72px;", base_css.data)
        self.assertIn(b"justify-content: center;", base_css.data)
        self.assertIn(b"display: contents;", base_css.data)
        self.assertIn(b".btn-primary,", base_css.data)
        self.assertIn(b".btn-primary:visited,", base_css.data)
        self.assertIn(b".btn-primary:active", base_css.data)
        self.assertIn(b"color: #ffffff;", base_css.data)
        self.assertIn(b"text-decoration: none;", base_css.data)
        self.assertIn(b"height: 44px;", base_css.data)
        self.assertIn(b"line-height: 1.25;", base_css.data)
        self.assertIn(b"box-sizing: border-box;", base_css.data)
        base_css.close()

        drawer_css = client.get("/static/app/css/sidebar-drawer.css")
        self.assertEqual(drawer_css.status_code, 200)
        self.assertIn(b"sidebar-drawer-toolbar", drawer_css.data)
        self.assertIn(b"sidebar-drawer-backdrop", drawer_css.data)
        self.assertIn(b"transform: translateX", drawer_css.data)
        self.assertIn(b"background-color: #ffffff;", drawer_css.data)
        self.assertIn(b"height: 100dvh;", drawer_css.data)
        self.assertIn(b"color: #64748b;", drawer_css.data)
        self.assertIn(b"color: #1e293b;", drawer_css.data)
        self.assertIn(b"color: #1d4ed8;", drawer_css.data)
        self.assertIn(b"background-color: #eff6ff;", drawer_css.data)
        self.assertIn(b"color: #334155;", drawer_css.data)
        self.assertIn(b".btn-post-sidebar", drawer_css.data)
        self.assertIn(b"background-color: #1d4ed8;", drawer_css.data)
        self.assertIn(b"color: #ffffff;", drawer_css.data)
        self.assertIn(b"padding: 13px 16px;", drawer_css.data)
        self.assertIn(b"border-radius: 12px;", drawer_css.data)
        self.assertIn(b"font-size: 14px;", drawer_css.data)
        self.assertIn(b"font-weight: 600;", drawer_css.data)
        self.assertIn(b"transition: background-color 0.15s ease;", drawer_css.data)
        drawer_css.close()

        workspace_css = client.get("/static/app/css/workspace.css")
        self.assertEqual(workspace_css.status_code, 200)
        self.assertIn(b"grid-template-columns: 265px", workspace_css.data)
        self.assertIn(b"gap: 28px;", workspace_css.data)
        self.assertIn(b"width: 330px;", workspace_css.data)
        self.assertIn(b"height: 42px;", workspace_css.data)
        self.assertIn(b"padding: 0 14px;", workspace_css.data)
        self.assertIn(b"body.events-admin .page", workspace_css.data)
        self.assertIn(b"body.labs-admin .page", workspace_css.data)
        self.assertIn(b"padding: 38px 56px 28px;", workspace_css.data)
        self.assertIn(b".event-admin-page .ev-container", workspace_css.data)
        self.assertIn(b".lab-admin-page .ev-container", workspace_css.data)
        workspace_css.close()

    def test_legal_pages_have_a_back_link(self):
        client = app.test_client()
        self.login(client)

        for path in ("/privacy-policy", "/terms-of-service", "/user-guide"):
            with self.subTest(path=path):
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b'class="legal-back"', response.data)
                self.assertIn(b'href="/home"', response.data)
                self.assertIn(b"history.back()", response.data)

    def test_profile_updates_contact_details_and_rejects_duplicate_email(self):
        with app.app_context():
            db.session.add(
                Profile(
                    id=2,
                    name="Other Student",
                    primary_email="other@example.com",
                    secondary_email="taken@example.com",
                    password_hash=generate_password_hash("password123"),
                    department="CSE",
                    student_id="UNI-2002",
                )
            )
            db.session.commit()

        client = app.test_client()
        self.login(client)
        profile_page = client.get("/profile/")
        self.assertEqual(profile_page.status_code, 200)
        self.assertIn(b"profile.css", profile_page.data)
        self.assertIn(b"Department", profile_page.data)
        self.assertIn(b"University ID", profile_page.data)
        self.assertNotIn(b'name="department"', profile_page.data)
        self.assertNotIn(b'name="student_id"', profile_page.data)
        with client.session_transaction() as auth_session:
            csrf = auth_session["_csrf_token"]

        response = client.post(
            "/profile/update",
            data={
                "_csrf_token": csrf,
                "name": "Updated Student",
                "phone_number": "+201012345678",
                "secondary_email": "backup@example.com",
                "department": "MIE",
                "student_id": "UNI-1001",
                "primary_email": "changed@example.com",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Profile details updated.", response.data)
        with app.app_context():
            profile = db.session.get(Profile, 1)
            self.assertEqual(profile.name, "Updated Student")
            self.assertEqual(profile.phone_number, "+201012345678")
            self.assertEqual(profile.secondary_email, "backup@example.com")
            self.assertEqual(profile.primary_email, "student@example.com")
            self.assertEqual(profile.department, "Testing")
            self.assertIsNone(profile.student_id)

        response = client.post(
            "/profile/update",
            data={
                "_csrf_token": csrf,
                "name": "Updated Student",
                "phone_number": "+201012345678",
                "secondary_email": "taken@example.com",
            },
            follow_redirects=True,
        )
        self.assertIn(b"already associated with another account", response.data)
        with app.app_context():
            profile = db.session.get(Profile, 1)
            self.assertEqual(profile.secondary_email, "backup@example.com")

    def test_profile_password_change_verifies_old_password_and_hashes_new_password(self):
        client = app.test_client()
        self.login(client)
        client.get("/profile/")
        with client.session_transaction() as auth_session:
            csrf = auth_session["_csrf_token"]

        bad_response = client.post(
            "/profile/password",
            data={
                "_csrf_token": csrf,
                "current_password": "wrong-password",
                "new_password": "ChangedPassword123",
                "confirm_password": "ChangedPassword123",
            },
            follow_redirects=True,
        )
        self.assertIn(b"current password is incorrect", bad_response.data)

        response = client.post(
            "/profile/password",
            data={
                "_csrf_token": csrf,
                "current_password": "password123",
                "new_password": "ChangedPassword123",
                "confirm_password": "ChangedPassword123",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Password updated successfully.", response.data)
        with app.app_context():
            profile = db.session.get(Profile, 1)
            self.assertTrue(
                check_password_hash(profile.password_hash, "ChangedPassword123")
            )
        self.assertEqual(client.get("/profile/").status_code, 200)

    def test_profile_photo_upload_is_private_validated_and_removable(self):
        with TemporaryDirectory() as upload_folder, patch.dict(
            app.config,
            {"PROFILE_UPLOAD_FOLDER": upload_folder},
        ), patch.dict(
            os.environ,
            {
                "CLOUDINARY_CLOUD_NAME": "",
                "CLOUDINARY_API_KEY": "",
                "CLOUDINARY_API_SECRET": "",
            },
        ):
            client = app.test_client()
            self.login(client)
            client.get("/profile/")
            with client.session_transaction() as auth_session:
                csrf = auth_session["_csrf_token"]

            invalid_response = client.post(
                "/profile/photo",
                data={
                    "_csrf_token": csrf,
                    "profile_photo": (BytesIO(b"not an image"), "photo.png"),
                },
                content_type="multipart/form-data",
                follow_redirects=True,
            )
            self.assertIn(b"Choose a valid JPG or PNG photo.", invalid_response.data)

            oversized_response = client.post(
                "/profile/photo",
                data={
                    "_csrf_token": csrf,
                    "profile_photo": (
                        BytesIO(
                            b"\x89PNG\r\n\x1a\n"
                            + b"x" * (2 * 1024 * 1024 - 7)
                        ),
                        "large.png",
                    ),
                },
                content_type="multipart/form-data",
                follow_redirects=True,
            )
            self.assertIn(b"2MB or smaller", oversized_response.data)

            photo_data = b"\x89PNG\r\n\x1a\nprofile-image-data"
            response = client.post(
                "/profile/photo",
                data={
                    "_csrf_token": csrf,
                    "profile_photo": (BytesIO(photo_data), "photo.png"),
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(response.status_code, 302)
            with app.app_context():
                profile = db.session.get(Profile, 1)
                filename = profile.profile_image_url
            self.assertIsNotNone(filename)

            photo_response = client.get(f"/profile/photo/{filename}")
            self.assertEqual(photo_response.status_code, 200)
            self.assertEqual(photo_response.data, photo_data)
            photo_response.close()

            unauthorized_client = app.test_client()
            self.assertEqual(
                unauthorized_client.get(f"/profile/photo/{filename}").status_code,
                302,
            )

            remove_response = client.post(
                "/profile/photo",
                data={"_csrf_token": csrf, "action": "remove"},
                follow_redirects=True,
            )
            self.assertIn(b"Profile photo removed.", remove_response.data)
            with app.app_context():
                profile = db.session.get(Profile, 1)
                self.assertIsNone(profile.profile_image_url)
            self.assertFalse((Path(upload_folder) / filename).exists())

    def test_fifth_wrong_password_locks_account_for_15_minutes(self):
        client = app.test_client()
        for _ in range(5):
            self.login(client, password="wrong-password")

        with app.app_context():
            profile = db.session.get(Profile, 1)
            self.assertEqual(profile.failed_login_attempts, 5)
            self.assertIsNotNone(profile.login_locked_until)
            seconds_remaining = (profile.login_locked_until - utc_now()).total_seconds()
            self.assertGreater(seconds_remaining, 890)
            self.assertLessEqual(seconds_remaining, 900)

        response = self.login(client, password="password123")
        self.assertEqual(response.status_code, 302)
        with client.session_transaction() as auth_session:
            self.assertNotIn("profile_id", auth_session)

    def test_login_succeeds_after_lockout_expires_and_resets_counter(self):
        with app.app_context():
            profile = db.session.get(Profile, 1)
            profile.failed_login_attempts = 5
            profile.login_locked_until = utc_now() - timedelta(seconds=1)
            db.session.commit()

        client = app.test_client()
        response = self.login(client)
        self.assertEqual(response.status_code, 302)

        with app.app_context():
            profile = db.session.get(Profile, 1)
            self.assertEqual(profile.failed_login_attempts, 0)
            self.assertIsNone(profile.login_locked_until)
            self.assertIsNotNone(profile.tokens)

    def test_password_reset_sends_15_minute_otp_and_updates_password_hash(self):
        client = app.test_client()
        csrf = self.csrf_token(client, "/forgot-password")
        with patch("routes.auth_pages.send_password_reset_email") as send_email:
            response = client.post(
                "/forgot-password",
                data={"email": "student@example.com", "_csrf_token": csrf},
            )

        self.assertEqual(response.status_code, 302)
        send_email.assert_called_once()
        recipient, otp = send_email.call_args.args
        self.assertEqual(recipient, "student@example.com")
        self.assertEqual(len(otp), 6)

        with app.app_context():
            reset_entry = PasswordReset.query.filter_by(profile_id=1).first()
            self.assertTrue(check_password_hash(reset_entry.code, otp))
            seconds_remaining = (reset_entry.expires_at - utc_now()).total_seconds()
            self.assertGreater(seconds_remaining, 890)
            self.assertLessEqual(seconds_remaining, 900)

        otp_page = client.get("/verify-otp")
        self.assertEqual(otp_page.status_code, 200)
        self.assertIn(b'href="https://outlook.office.com/mail/"', otp_page.data)
        self.assertIn(b'target="_blank"', otp_page.data)
        self.assertIn(b'rel="noopener noreferrer"', otp_page.data)
        self.assertIn(b">Open Outlook</a>", otp_page.data)
        self.assertIn(b'autocomplete="one-time-code"', otp_page.data)
        self.assertIn(b'inputmode="numeric"', otp_page.data)
        self.assertIn(b"app/js/otp.js", otp_page.data)
        self.assertIn(b"Please check your Junk/Spam folder.", otp_page.data)

        response = client.post("/verify-otp", data={"digits": list(otp), "_csrf_token": csrf})
        self.assertEqual(response.status_code, 302)

        with app.app_context():
            reset_entry = PasswordReset.query.filter_by(profile_id=1).first()
            self.assertFalse(check_password_hash(reset_entry.code, otp))

        new_password = "ChangedPass123!"
        response = client.post(
            "/reset-password",
            data={"password": new_password, "confirm": new_password, "_csrf_token": csrf},
        )
        self.assertEqual(response.status_code, 302)

        with app.app_context():
            profile = db.session.get(Profile, 1)
            self.assertNotEqual(profile.password_hash, new_password)
            self.assertTrue(check_password_hash(profile.password_hash, new_password))
            self.assertEqual(profile.password_resets, [])

    def test_password_reset_mail_uses_outlook_starttls(self):
        with app.test_request_context("/"):
            with patch("services.password_reset_email.smtplib.SMTP") as smtp_factory:
                send_password_reset_email("student@example.com", "123456")

        smtp_factory.assert_called_once_with(
            OUTLOOK_SMTP_SERVER,
            OUTLOOK_SMTP_PORT,
            timeout=15,
        )
        smtp = smtp_factory.return_value.__enter__.return_value
        smtp.starttls.assert_called_once()
        smtp.login.assert_called_once_with(
            "student-hub@outlook.com",
            "test-mail-app-password",
        )
        sent_message = smtp.send_message.call_args.args[0]
        self.assertEqual(sent_message["To"], "student@example.com")
        self.assertIn("123456", sent_message.get_body(preferencelist=("plain",)).get_content())

    def test_password_reset_mail_uses_gmail_starttls(self):
        app.config["MAIL_EMAIL"] = "studenthub@gmail.com"
        app.config["MAIL_APP_PASSWORD"] = "test-gmail-app-password"

        with app.test_request_context("/"):
            with patch("services.password_reset_email.smtplib.SMTP") as smtp_factory:
                send_password_reset_email("student@example.com", "123456")

        smtp_factory.assert_called_once_with(
            GMAIL_SMTP_SERVER,
            GMAIL_SMTP_PORT,
            timeout=15,
        )
        smtp = smtp_factory.return_value.__enter__.return_value
        smtp.starttls.assert_called_once()
        smtp.login.assert_called_once_with(
            "studenthub@gmail.com",
            "test-gmail-app-password",
        )

    def test_admin_can_assign_ta_department_role(self):
        with app.app_context():
            admin = db.session.get(Profile, 1)
            admin.role = "admin"
            db.session.add(
                Profile(
                    id=2,
                    name="Test TA",
                    primary_email="ta@example.com",
                    password_hash=generate_password_hash("password123"),
                    department="Testing",
                )
            )
            db.session.commit()

        student_client = app.test_client()
        self.login(student_client, email="ta@example.com")
        self.assertEqual(student_client.get("/admin/roles/").status_code, 403)
        self.assertEqual(
            student_client.post("/admin/roles/create").status_code,
            403,
        )

        admin_client = app.test_client()
        self.login(admin_client)
        self.assertEqual(admin_client.get("/admin/roles/").status_code, 200)
        with admin_client.session_transaction() as auth_session:
            csrf = auth_session["_csrf_token"]

        response = admin_client.post(
            "/admin/roles/2",
            data={"role": "ta:ARC", "_csrf_token": csrf},
        )
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            profile = db.session.get(Profile, 2)
            self.assertEqual(profile.role, "ta:ARC")

    def test_admin_can_edit_existing_account_details_and_password(self):
        with app.app_context():
            admin = db.session.get(Profile, 1)
            admin.role = "admin"
            db.session.add(
                Profile(
                    id=2,
                    name="Existing Student",
                    primary_email="existing@example.com",
                    password_hash=generate_password_hash("password123"),
                    role="student",
                    department="MIE",
                    tokens="active-session-token",
                )
            )
            db.session.commit()

        admin_client = app.test_client()
        self.login(admin_client)
        admin_client.get("/admin/roles/")
        with admin_client.session_transaction() as auth_session:
            csrf = auth_session["_csrf_token"]

        response = admin_client.post(
            "/admin/roles/2/edit",
            data={
                "name": "Updated Account",
                "email": "updated@example.com",
                "secondary_email": "backup@example.com",
                "phone_number": "+201234567890",
                "student_id": "UNI-2002",
                "department": "CSE",
                "role": "ta:CSE",
                "password": "NewSecurePassword123",
                "_csrf_token": csrf,
            },
        )
        self.assertEqual(response.status_code, 302)

        with app.app_context():
            profile = db.session.get(Profile, 2)
            self.assertEqual(profile.name, "Updated Account")
            self.assertEqual(profile.primary_email, "updated@example.com")
            self.assertEqual(profile.secondary_email, "backup@example.com")
            self.assertEqual(profile.phone_number, "+201234567890")
            self.assertEqual(profile.student_id, "UNI-2002")
            self.assertEqual(profile.role, "ta:CSE")
            self.assertEqual(profile.department, "CSE")
            self.assertTrue(
                check_password_hash(profile.password_hash, "NewSecurePassword123")
            )
            self.assertIsNone(profile.tokens)

    def test_admin_account_edit_rejects_duplicate_contact_email(self):
        with app.app_context():
            admin = db.session.get(Profile, 1)
            admin.role = "admin"
            db.session.add(
                Profile(
                    id=2,
                    name="Existing Student",
                    primary_email="existing@example.com",
                    password_hash=generate_password_hash("password123"),
                    department="MIE",
                )
            )
            db.session.commit()

        admin_client = app.test_client()
        self.login(admin_client)
        admin_client.get("/admin/roles/")
        with admin_client.session_transaction() as auth_session:
            csrf = auth_session["_csrf_token"]

        response = admin_client.post(
            "/admin/roles/2/edit",
            data={
                "name": "Existing Student",
                "email": "student@example.com",
                "department": "MIE",
                "role": "student",
                "_csrf_token": csrf,
            },
            follow_redirects=True,
        )
        self.assertIn(b"already associated with another account", response.data)
        with app.app_context():
            profile = db.session.get(Profile, 2)
            self.assertEqual(profile.primary_email, "existing@example.com")

    def test_admin_can_create_account_with_hashed_password_and_role(self):
        with app.app_context():
            profile = db.session.get(Profile, 1)
            profile.role = "admin"
            db.session.commit()

        admin_client = app.test_client()
        self.login(admin_client)
        events_page = admin_client.get("/events")
        self.assertEqual(events_page.status_code, 302)
        self.assertEqual(events_page.location, "/events/manage/")
        roles_page = admin_client.get("/admin/roles/")
        self.assertEqual(roles_page.status_code, 200)
        self.assertIn(b'href="/events/manage/" class="nav-link', roles_page.data)
        self.assertNotIn(b">Manage Events</a>", roles_page.data)
        self.assertIn(b'id="create-account-dialog"', roles_page.data)
        self.assertIn(b'name="student_id"', roles_page.data)
        self.assertIn(b'<select id="new-department" name="department" required>', roles_page.data)
        self.assertIn(b"Electronics and Communications Engineering (EEC)", roles_page.data)
        self.assertLess(
            roles_page.data.index(b">Lost &amp; Found</a>"),
            roles_page.data.index(b">Manage Roles</a>"),
        )
        self.assertIn(b'class="role-row"', roles_page.data)
        self.assertIn(b">Edit</button>", roles_page.data)
        self.assertIn(b"Save changes", roles_page.data)
        css_response = admin_client.get("/static/app/css/admin-roles.css")
        self.assertEqual(css_response.status_code, 200)
        self.assertIn(
            b"grid-template-columns: minmax(0, 1.25fr) "
            b"minmax(140px, 0.7fr) 162px;",
            css_response.data,
        )
        css_response.close()
        js_response = admin_client.get("/static/app/js/admin-roles.js")
        self.assertEqual(js_response.status_code, 200)
        js_response.close()
        with admin_client.session_transaction() as auth_session:
            csrf = auth_session["_csrf_token"]

        account_data = {
            "name": "New Teaching Assistant",
            "email": " TA@example.com ",
            "password": "SecurePassword123",
            "role": "ta:CSE",
            "student_id": "UNI-2026001",
            "department": "CSE",
            "_csrf_token": csrf,
        }
        response = admin_client.post("/admin/roles/create", data=account_data)
        self.assertEqual(response.status_code, 302)

        with app.app_context():
            profile = Profile.query.filter_by(primary_email="ta@example.com").one()
            self.assertEqual(profile.name, "New Teaching Assistant")
            self.assertEqual(profile.role, "ta:CSE")
            self.assertEqual(profile.department, "CSE")
            self.assertEqual(profile.student_id, "UNI-2026001")
            self.assertTrue(
                check_password_hash(profile.password_hash, "SecurePassword123")
            )

        login_client = app.test_client()
        login_response = self.login(
            login_client,
            email="ta@example.com",
            password="SecurePassword123",
        )
        self.assertEqual(login_response.status_code, 302)
        self.assertEqual(login_client.get("/events").status_code, 200)

        duplicate_response = admin_client.post(
            "/admin/roles/create",
            data=account_data,
            follow_redirects=True,
        )
        self.assertIn(b"An account with that email already exists.", duplicate_response.data)
        with app.app_context():
            self.assertEqual(
                Profile.query.filter_by(primary_email="ta@example.com").count(),
                1,
            )

        duplicate_id_data = {**account_data, "email": "another@example.com"}
        duplicate_id_response = admin_client.post(
            "/admin/roles/create",
            data=duplicate_id_data,
            follow_redirects=True,
        )
        self.assertIn(
            b"An account with that University ID already exists.",
            duplicate_id_response.data,
        )
        with app.app_context():
            self.assertIsNone(
                Profile.query.filter_by(primary_email="another@example.com").first()
            )

        invalid_department_data = {
            **account_data,
            "name": "Invalid Department",
            "email": "invalid-department@example.com",
            "role": "student",
            "student_id": "",
            "department": "Testing",
        }
        invalid_department_response = admin_client.post(
            "/admin/roles/create",
            data=invalid_department_data,
            follow_redirects=True,
        )
        self.assertIn(b"Choose a valid department.", invalid_department_response.data)
        with app.app_context():
            self.assertIsNone(
                Profile.query.filter_by(
                    primary_email="invalid-department@example.com"
                ).first()
            )

        valid_department_data = {
            **invalid_department_data,
            "name": "Assigned Department",
            "email": "assigned-department@example.com",
            "department": "MIE",
        }
        valid_department_response = admin_client.post(
            "/admin/roles/create",
            data=valid_department_data,
        )
        self.assertEqual(valid_department_response.status_code, 302)
        with app.app_context():
            created_profile = Profile.query.filter_by(
                primary_email="assigned-department@example.com"
            ).one()
            self.assertEqual(created_profile.department, "MIE")

    def test_student_lab_page_uses_browse_layout_without_management_actions(self):
        with app.app_context():
            db.session.add(
                Lab(
                    id=1,
                    name="CSE Lab",
                    department="CSE",
                    capacity=20,
                    room="101",
                )
            )
            db.session.commit()

        client = app.test_client()
        self.login(client)
        default_labs_page = client.get("/labs")
        labs_page = client.get("/labs?view=all")

        self.assertRegex(
            default_labs_page.data.decode(),
            r'<a\s+href="/labs\?view=available[^"]*"\s+class="sidebar-item active"',
        )
        self.assertLess(
            labs_page.data.index(b">Available</span>"),
            labs_page.data.index(b">All Labs</span>"),
        )
        self.assertEqual(labs_page.status_code, 200)
        self.assertIn(b"workspace-sidebar", labs_page.data)
        self.assertIn(b'data-sidebar-toggle="labs-sidebar"', labs_page.data)
        self.assertIn(b'id="labs-sidebar"', labs_page.data)
        self.assertIn(b"sidebar-drawer-toolbar", labs_page.data)
        self.assertIn(b"lab-grid", labs_page.data)
        self.assertIn(b'class="ev-search-box workspace-search"', labs_page.data)
        self.assertIn(b'class="ev-workspace workspace-grid"', labs_page.data)
        self.assertIn(b'class="events-grid"', labs_page.data)
        self.assertLess(
            labs_page.data.index(b'id="page-title"'),
            labs_page.data.index(b'id="labSearchInput"'),
        )
        self.assertIn(b"CSE Lab", labs_page.data)
        self.assertIn(b"labs-student.css", labs_page.data)
        self.assertNotIn(b"My Bookings", labs_page.data)
        self.assertNotIn(b"Your upcoming bookings", labs_page.data)
        self.assertNotIn(b"Manage lab", labs_page.data)
        self.assertNotIn(b"+ Add lab", labs_page.data)

    def test_student_can_reserve_and_cancel_lab_slot(self):
        with app.app_context():
            lab = Lab(
                id=1,
                name="CSE Lab",
                department="CSE",
                capacity=20,
                room="101",
                status="available",
            )
            db.session.add(lab)
            db.session.flush()
            slot = LabSlot(
                id=1,
                lab_id=lab.id,
                date=date.today() + timedelta(days=1),
                start_time=time_of_day(10, 0),
                end_time=time_of_day(12, 0),
                capacity=20,
                is_active=True,
            )
            second_day_slot = LabSlot(
                id=2,
                lab_id=lab.id,
                date=date.today() + timedelta(days=2),
                start_time=time_of_day(13, 0),
                end_time=time_of_day(15, 0),
                capacity=20,
                is_active=True,
            )
            db.session.add_all([slot, second_day_slot])
            db.session.commit()

        client = app.test_client()
        self.login(client)
        csrf = self.csrf_token(client, "/labs/1")
        booking_page = client.get("/labs/1")

        self.assertEqual(booking_page.status_code, 200)
        self.assertIn(b"Your reservation", booking_page.data)
        self.assertNotIn(b"Lab reservation", booking_page.data)
        self.assertNotIn(b"sidebar-count", booking_page.data)
        self.assertIn(b"10:00", booking_page.data)
        self.assertIn(b"Available Time Slots", booking_page.data)
        self.assertIn(b"slot-card", booking_page.data)
        self.assertIn(
            b'id="slotSelectionError" role="alert" hidden',
            booking_page.data,
        )
        self.assertIn(
            b'id="reserveSlotButton" form="labReservationForm">Reserve Slot',
            booking_page.data,
        )
        self.assertEqual(booking_page.data.count(b'class="slot-day-button'), 2)
        self.assertEqual(booking_page.data.count(b'data-slot-day='), 2)
        self.assertIn(b'aria-pressed="true"', booking_page.data)

        missing_slot_response = client.post(
            "/labs/1/book",
            data={"_csrf_token": csrf},
        )
        self.assertEqual(missing_slot_response.status_code, 302)
        missing_slot_page = client.get(missing_slot_response.location)
        self.assertIn(
            b"Please select a time slot before reserving this lab.",
            missing_slot_page.data,
        )
        with app.app_context():
            self.assertEqual(LabReservation.query.count(), 0)

        with patch("services.notifications.send_push_notification") as booking_push:
            reserve_response = client.post(
                "/labs/1/book",
                data={"_csrf_token": csrf, "slot_id": "1"},
            )
        self.assertEqual(reserve_response.status_code, 302)
        self.assertIn("/labs/reservations/", reserve_response.location)
        confirmed_page = client.get(reserve_response.location)
        self.assertEqual(confirmed_page.status_code, 200)
        self.assertIn(b"You're booked", confirmed_page.data)
        self.assertNotIn(b"Lab reservation", confirmed_page.data)
        self.assertNotIn(b"sidebar-count", confirmed_page.data)
        self.assertIn(
            b'href="/labs?view=mine">Back to My Reservations</a>',
            confirmed_page.data,
        )
        with app.app_context():
            reservation = LabReservation.query.filter_by(
                profile_id=1,
                slot_id=1,
            ).one()
            self.assertEqual(reservation.status, "confirmed")
            booking_push.assert_called_once_with(
                1,
                "Lab reservation confirmed",
                "Your reservation for CSE Lab on "
                f"{date.today() + timedelta(days=1)} at 10:00 is confirmed.",
                "/labs?view=mine",
            )

        labs_page = client.get("/labs")
        self.assertNotIn(b"My Bookings", labs_page.data)
        self.assertNotIn(b"Your upcoming bookings", labs_page.data)
        bookings_page = client.get("/labs/bookings")
        self.assertEqual(bookings_page.status_code, 302)
        self.assertEqual(bookings_page.location, "/labs?view=mine")
        reservations_page = client.get(bookings_page.location)
        self.assertEqual(reservations_page.status_code, 200)
        self.assertIn(b"My Reservations", reservations_page.data)
        self.assertIn(b"CSE Lab", reservations_page.data)

        with patch("services.notifications.send_push_notification") as cancel_push:
            cancel_response = client.post(
                "/labs/1/slots/1/cancel",
                data={"_csrf_token": csrf},
            )
        self.assertEqual(cancel_response.status_code, 302)
        with app.app_context():
            reservation = LabReservation.query.filter_by(
                profile_id=1,
                slot_id=1,
            ).one()
            self.assertEqual(reservation.status, "cancelled")
            notifications = Notification.query.filter_by(profile_id=1).order_by(
                Notification.id
            ).all()
            self.assertEqual(
                [notification.title for notification in notifications],
                ["Lab reservation confirmed", "Lab reservation cancelled"],
            )
            cancel_push.assert_called_once_with(
                1,
                "Lab reservation cancelled",
                "Your reservation for CSE Lab on "
                f"{date.today() + timedelta(days=1)} at 10:00 was cancelled.",
                "/labs?view=mine",
            )

    def test_lab_reservation_notifications_are_student_only(self):
        with app.app_context():
            ta = Profile(
                id=2,
                name="Test TA",
                primary_email="ta@example.com",
                password_hash=generate_password_hash("password123"),
                role="ta:CSE",
                department="CSE",
            )
            lab = Lab(
                id=1,
                name="CSE Lab",
                department="CSE",
                capacity=20,
                room="101",
                status="available",
            )
            db.session.add_all([ta, lab])
            db.session.flush()
            db.session.add(
                LabSlot(
                    id=1,
                    lab_id=lab.id,
                    date=date.today() + timedelta(days=1),
                    start_time=time_of_day(10, 0),
                    end_time=time_of_day(12, 0),
                    capacity=20,
                    is_active=True,
                )
            )
            db.session.commit()

        client = app.test_client()
        self.login(client, email="ta@example.com")
        csrf = self.csrf_token(client, "/labs")
        with patch("services.notifications.send_push_notification") as send_push:
            response = client.post(
                "/labs/1/book",
                data={"_csrf_token": csrf, "slot_id": "1"},
            )

        self.assertEqual(response.status_code, 403)
        with app.app_context():
            self.assertEqual(LabReservation.query.filter_by(profile_id=2).count(), 0)
            self.assertEqual(Notification.query.filter_by(profile_id=2).count(), 0)
        send_push.assert_not_called()

    def test_24_hour_reminders_are_student_only_and_deduplicated(self):
        now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
        event_start = now.replace(tzinfo=None) + timedelta(hours=23)
        lab_start = (now + timedelta(hours=23)).astimezone(
            ZoneInfo("Africa/Cairo")
        )
        with app.app_context():
            ta = Profile(
                id=2,
                name="Test TA",
                primary_email="ta@example.com",
                password_hash=generate_password_hash("password123"),
                role="ta:CSE",
                department="CSE",
            )
            event = Event(
                id=1,
                event_name="Reminder Event",
                organizer="Student Hub",
                location="Room 1",
                date=event_start.date(),
                start_time=event_start.time(),
                end_time=(event_start + timedelta(hours=1)).time(),
                capacity=20,
                category="Workshop",
            )
            lab = Lab(
                id=1,
                name="CSE Lab",
                department="CSE",
                capacity=20,
                room="101",
                status="available",
            )
            db.session.add_all([ta, event, lab])
            db.session.flush()
            slot = LabSlot(
                id=1,
                lab_id=lab.id,
                date=lab_start.date(),
                start_time=lab_start.time().replace(tzinfo=None),
                end_time=(lab_start + timedelta(hours=1)).time().replace(
                    tzinfo=None
                ),
                capacity=20,
                is_active=True,
            )
            db.session.add(slot)
            db.session.flush()
            db.session.add_all(
                [
                    EventReservation(
                        profile_id=1,
                        event_id=event.id,
                        reminder=True,
                    ),
                    EventReservation(
                        profile_id=ta.id,
                        event_id=event.id,
                        reminder=True,
                    ),
                    LabReservation(
                        profile_id=1,
                        slot_id=slot.id,
                        reminder_enabled=True,
                    ),
                    LabReservation(
                        profile_id=ta.id,
                        slot_id=slot.id,
                        reminder_enabled=True,
                    ),
                ]
            )
            db.session.commit()

        with patch("services.reminders.send_push_notification") as send_push:
            with app.app_context():
                first = process_reminders(now)
                second = process_reminders(now)
                self.assertEqual(first, {"events": 1, "labs": 1})
                self.assertEqual(second, {"events": 0, "labs": 0})
                self.assertEqual(
                    Notification.query.filter_by(profile_id=1).count(),
                    2,
                )
                self.assertEqual(
                    Notification.query.filter_by(profile_id=2).count(),
                    0,
                )
                lab_notification = Notification.query.filter_by(
                    profile_id=1,
                    title="Lab reservation reminder",
                ).one()
                self.assertEqual(
                    lab_notification.url,
                    "/labs/reservations/1",
                )
                self.assertIn("Cairo time", lab_notification.description)
                event_reservation = EventReservation.query.filter_by(
                    profile_id=1,
                    event_id=1,
                ).one()
                lab_reservation = LabReservation.query.filter_by(
                    profile_id=1,
                    slot_id=1,
                ).one()
                self.assertEqual(
                    event_reservation.reminder_sent_at,
                    now.replace(tzinfo=None),
                )
                self.assertEqual(
                    lab_reservation.reminder_sent_at,
                    now.replace(tzinfo=None),
                )

        self.assertEqual(send_push.call_count, 2)
        lab_push = [
            call.args
            for call in send_push.call_args_list
            if call.args[1] == "Lab reservation reminder"
        ]
        self.assertEqual(len(lab_push), 1)
        self.assertEqual(lab_push[0][0], 1)
        self.assertIn("Cairo time", lab_push[0][2])
        self.assertEqual(lab_push[0][3], "/labs/reservations/1")

    def test_lab_reminder_can_be_scheduled_and_is_cleared_on_cancellation(self):
        now_cairo = datetime.now(ZoneInfo("Africa/Cairo"))
        soon_start = now_cairo + timedelta(hours=12)
        with app.app_context():
            labs = [
                Lab(
                    id=1,
                    name="CSE Lab",
                    department="CSE",
                    capacity=20,
                    room="101",
                    status="available",
                ),
                Lab(
                    id=2,
                    name="Physics Lab",
                    department="CSE",
                    capacity=20,
                    room="102",
                    status="available",
                ),
            ]
            db.session.add_all(labs)
            db.session.flush()
            other_student = Profile(
                id=2,
                name="Another Student",
                primary_email="another@example.com",
                password_hash=generate_password_hash("password123"),
                department="CSE",
            )
            db.session.add(other_student)
            future_slot = LabSlot(
                id=1,
                lab_id=1,
                date=date.today() + timedelta(days=3),
                start_time=time_of_day(10, 0),
                end_time=time_of_day(12, 0),
                capacity=20,
                is_active=True,
            )
            soon_slot = LabSlot(
                id=2,
                lab_id=2,
                date=soon_start.date(),
                start_time=soon_start.time().replace(second=0, microsecond=0),
                end_time=(soon_start + timedelta(hours=1))
                .time()
                .replace(second=0, microsecond=0),
                capacity=20,
                is_active=True,
            )
            db.session.add_all([future_slot, soon_slot])
            db.session.flush()
            too_soon_reservation = LabReservation(
                id=2,
                profile_id=1,
                slot_id=soon_slot.id,
                status="confirmed",
            )
            other_reservation = LabReservation(
                id=3,
                profile_id=other_student.id,
                slot_id=future_slot.id,
                status="confirmed",
            )
            db.session.add_all([too_soon_reservation, other_reservation])
            db.session.commit()

        client = app.test_client()
        self.login(client)
        csrf = self.csrf_token(client, "/labs/1")
        with patch("services.notifications.send_push_notification"):
            reserve_response = client.post(
                "/labs/1/book",
                data={"_csrf_token": csrf, "slot_id": "1"},
            )
        self.assertEqual(reserve_response.status_code, 302)
        reservation_id = int(reserve_response.location.rsplit("/", 1)[-1])
        confirmation_url = reserve_response.location
        confirmation_page = client.get(confirmation_url)
        self.assertIn(b"Send Reminder", confirmation_page.data)
        self.assertNotIn(b"Add to Calendar", confirmation_page.data)

        reminder_response = client.post(
            f"/labs/bookings/{reservation_id}/reminder",
            data={"_csrf_token": csrf},
        )
        self.assertEqual(reminder_response.status_code, 302)
        reminder_page = client.get(reminder_response.location)
        self.assertIn(b"Reminder Set (24h before)", reminder_page.data)
        self.assertIn(b"Reminder set for 24 hours before your lab slot.", reminder_page.data)
        with app.app_context():
            reservation = db.session.get(LabReservation, reservation_id)
            self.assertTrue(reservation.reminder_enabled)
            self.assertIsNone(reservation.reminder_sent_at)

        other_owner_response = client.post(
            "/labs/bookings/3/reminder",
            data={"_csrf_token": csrf},
        )
        self.assertEqual(other_owner_response.status_code, 404)

        too_soon_page = client.get("/labs/reservations/2")
        self.assertIn(b"Starts in less than 24h", too_soon_page.data)
        self.assertIn(b'class="btn-disabled" disabled', too_soon_page.data)
        too_soon_response = client.post(
            "/labs/bookings/2/reminder",
            data={"_csrf_token": csrf},
        )
        self.assertEqual(too_soon_response.status_code, 302)
        too_soon_error = client.get(too_soon_response.location)
        self.assertIn(
            b"starts in less than 24 hours",
            too_soon_error.data,
        )

        with patch("services.notifications.send_push_notification"):
            cancel_response = client.post(
                "/labs/1/slots/1/cancel",
                data={"_csrf_token": csrf},
            )
        self.assertEqual(cancel_response.status_code, 302)
        with app.app_context():
            reservation = db.session.get(LabReservation, reservation_id)
            self.assertEqual(reservation.status, "cancelled")
            self.assertFalse(reservation.reminder_enabled)
        cancelled_reminder_response = client.post(
            f"/labs/bookings/{reservation_id}/reminder",
            data={"_csrf_token": csrf},
        )
        self.assertEqual(cancelled_reminder_response.status_code, 404)

    def test_reminder_cron_endpoint_requires_configured_secret(self):
        app.config["CRON_SECRET"] = "cron-secret"
        client = app.test_client()

        response = client.post("/api/cron/send-reminders")
        self.assertEqual(response.status_code, 401)

        with patch("routes.reminders_pages.process_reminders") as process:
            process.return_value = {"events": 1, "labs": 2}
            response = client.post(
                "/api/cron/send-reminders",
                headers={"Authorization": "Bearer cron-secret"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {"status": "ok", "events": 1, "labs": 2},
        )
        process.assert_called_once_with()

    def test_student_cannot_reserve_second_slot_in_same_lab(self):
        with app.app_context():
            lab = Lab(
                id=1,
                name="CSE Lab",
                department="CSE",
                capacity=20,
                room="101",
                status="available",
            )
            db.session.add(lab)
            db.session.flush()
            db.session.add_all(
                [
                    LabSlot(
                        id=1,
                        lab_id=lab.id,
                        date=date.today() + timedelta(days=1),
                        start_time=time_of_day(10, 0),
                        end_time=time_of_day(12, 0),
                        capacity=20,
                        is_active=True,
                    ),
                    LabSlot(
                        id=2,
                        lab_id=lab.id,
                        date=date.today() + timedelta(days=2),
                        start_time=time_of_day(10, 0),
                        end_time=time_of_day(12, 0),
                        capacity=20,
                        is_active=True,
                    ),
                ]
            )
            db.session.commit()

        client = app.test_client()
        self.login(client)
        csrf = self.csrf_token(client, "/labs/1")
        first_response = client.post(
            "/labs/1/reserve",
            data={"_csrf_token": csrf, "slot_id": "1"},
        )
        self.assertEqual(first_response.status_code, 302)

        second_response = client.post(
            "/labs/1/reserve",
            data={"_csrf_token": csrf, "slot_id": "2"},
        )
        self.assertEqual(second_response.status_code, 302)
        with app.app_context():
            reservations = LabReservation.query.filter(
                LabReservation.profile_id == 1,
                LabReservation.status != "cancelled",
            ).all()
            self.assertEqual(len(reservations), 1)
            self.assertEqual(reservations[0].slot_id, 1)

        lab_page = client.get("/labs/1")
        self.assertEqual(lab_page.status_code, 200)
        self.assertIn(b"Your reservation is active", lab_page.data)
        self.assertIn(b"Cancel Reservation", lab_page.data)

    def test_lab_slot_reservation_rejects_full_and_overlapping_slots(self):
        with app.app_context():
            lab = Lab(
                id=1,
                name="CSE Lab",
                department="CSE",
                capacity=20,
                room="101",
                status="available",
            )
            db.session.add(lab)
            db.session.flush()
            first_slot = LabSlot(
                id=1,
                lab_id=lab.id,
                date=date.today() + timedelta(days=1),
                start_time=time_of_day(10, 0),
                end_time=time_of_day(12, 0),
                capacity=1,
                is_active=True,
            )
            second_slot = LabSlot(
                id=2,
                lab_id=lab.id,
                date=date.today() + timedelta(days=1),
                start_time=time_of_day(11, 0),
                end_time=time_of_day(13, 0),
                capacity=20,
                is_active=True,
            )
            db.session.add_all([first_slot, second_slot])
            db.session.flush()
            db.session.add(
                LabReservation(
                    profile_id=1,
                    slot_id=first_slot.id,
                    status="confirmed",
                )
            )
            db.session.commit()

        client = app.test_client()
        self.login(client)
        csrf = self.csrf_token(client, "/labs/1/book")

        overlap_response = client.post(
            "/labs/1/slots/2/reserve",
            data={"_csrf_token": csrf},
        )
        self.assertEqual(overlap_response.status_code, 302)
        with app.app_context():
            overlap = LabReservation.query.filter_by(
                profile_id=1,
                slot_id=2,
            ).first()
            self.assertIsNone(overlap)

        with app.app_context():
            existing = LabReservation.query.filter_by(
                profile_id=1,
                slot_id=1,
            ).one()
            existing.status = "cancelled"
            db.session.commit()
            other_profile = Profile(
                name="Other Student",
                primary_email="other.student@example.com",
                password_hash=generate_password_hash("password123"),
                department="CSE",
            )
            db.session.add(other_profile)
            db.session.flush()
            db.session.add(
                LabReservation(
                    profile_id=other_profile.id,
                    slot_id=1,
                    status="confirmed",
                )
            )
            db.session.commit()

        full_response = client.post(
            "/labs/1/slots/1/reserve",
            data={"_csrf_token": csrf},
        )
        self.assertEqual(full_response.status_code, 302)
        with app.app_context():
            reservations = LabReservation.query.filter_by(slot_id=1).filter(
                LabReservation.status != "cancelled"
            ).all()
            self.assertEqual(len(reservations), 1)

    def test_student_events_page_places_search_with_filters(self):
        client = app.test_client()
        self.login(client)
        events_page = client.get("/events")

        self.assertEqual(events_page.status_code, 200)
        self.assertLess(
            events_page.data.index(b"Open Spots"),
            events_page.data.index(b"All Events"),
        )
        self.assertRegex(
            events_page.data.decode(),
            r'class="sidebar-item active">\s*<span class="sidebar-item-left">.*?<span>Open Spots</span>',
        )
        self.assertIn(b'class="events-student"', events_page.data)
        self.assertIn(b'data-sidebar-toggle="events-sidebar"', events_page.data)
        self.assertIn(b'id="events-sidebar"', events_page.data)
        self.assertIn(b"sidebar-drawer-toolbar", events_page.data)
        self.assertIn(b'class="ev-container workspace-container"', events_page.data)
        self.assertIn(b'class="ev-workspace workspace-grid"', events_page.data)
        self.assertIn(b'class="ev-sidebar workspace-sidebar sidebar-drawer-panel"', events_page.data)
        self.assertLess(
            events_page.data.index(b'class="sidebar-drawer-toolbar"'),
            events_page.data.index(b'id="eventSearchInput"'),
        )

    def test_student_marketplace_pages_include_shared_sidebar_drawer_toolbar(self):
        client = app.test_client()
        self.login(client)

        for path, panel_id, action in [
            ("/used-items", "used-items-sidebar", "+ Post an Item"),
            ("/lost-found", "lost-found-sidebar", "+ Report an Item"),
        ]:
            with self.subTest(path=path):
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(
                    f'data-sidebar-toggle="{panel_id}"'.encode(),
                    response.data,
                )
                self.assertIn(f'id="{panel_id}"'.encode(), response.data)
                self.assertIn(action.encode(), response.data)
                self.assertIn(b"sidebar-drawer-toolbar", response.data)

    def test_student_events_page_shows_low_seat_badges(self):
        with app.app_context():
            db.session.add_all(
                [
                    Event(
                        id=1,
                        event_name="Nearly Full Workshop",
                        organizer="Engineering Society",
                        location="Room 12",
                        date=date.today() + timedelta(days=1),
                        start_time=time_of_day(10),
                        end_time=time_of_day(12),
                        capacity=10,
                        category="Workshop",
                    ),
                    Event(
                        id=2,
                        event_name="Open Seminar",
                        organizer="Engineering Society",
                        location="Room 13",
                        date=date.today() + timedelta(days=2),
                        start_time=time_of_day(10),
                        end_time=time_of_day(12),
                        capacity=11,
                        category="Seminar",
                    ),
                    Event(
                        id=3,
                        event_name="Last Seat Talk",
                        organizer="Engineering Society",
                        location="Room 14",
                        date=date.today() + timedelta(days=3),
                        start_time=time_of_day(10),
                        end_time=time_of_day(12),
                        capacity=1,
                        category="Seminar",
                    ),
                    *[
                        Profile(
                            id=profile_id,
                            name=f"Reserved Student {profile_id}",
                            primary_email=f"reserved{profile_id}@example.com",
                            password_hash="unused",
                            department="Testing",
                        )
                        for profile_id in range(2, 6)
                    ],
                    *[
                        EventReservation(profile_id=profile_id, event_id=1)
                        for profile_id in range(2, 6)
                    ],
                ]
            )
            db.session.commit()

        client = app.test_client()
        self.login(client)
        events_page = client.get("/events")

        self.assertIn(
            b'class="status-badge status-spots-left">6 spots left',
            events_page.data,
        )
        self.assertIn(b"Capacity: <strong>11</strong> seats", events_page.data)
        self.assertIn(b"Capacity: <strong>10</strong> seats", events_page.data)
        self.assertIn(b'class="status-badge status-open">Open</span>', events_page.data)
        self.assertIn(
            b'class="status-badge status-spots-left">1 spot left',
            events_page.data,
        )

    def test_open_spots_excludes_registered_events_and_restores_them_after_cancellation(self):
        with app.app_context():
            db.session.add_all(
                [
                    Event(
                        id=1,
                        event_name="Registered Open Workshop",
                        organizer="Engineering Society",
                        location="Room 12",
                        date=date.today() + timedelta(days=1),
                        start_time=time_of_day(10),
                        end_time=time_of_day(12),
                        capacity=5,
                        category="Workshop",
                        registration_status="open",
                    ),
                    Event(
                        id=2,
                        event_name="Unregistered Open Seminar",
                        organizer="Engineering Society",
                        location="Room 13",
                        date=date.today() + timedelta(days=2),
                        start_time=time_of_day(10),
                        end_time=time_of_day(12),
                        capacity=5,
                        category="Seminar",
                        registration_status="open",
                    ),
                    EventReservation(
                        profile_id=1,
                        event_id=1,
                        status="registered",
                    ),
                    StarredEvent(profile_id=1, event_id=1),
                ]
            )
            db.session.commit()

        client = app.test_client()
        self.login(client)
        with client.session_transaction() as auth_session:
            csrf = auth_session["_csrf_token"]

        open_page = client.get("/events?view=open")
        self.assertIn(b"Unregistered Open Seminar", open_page.data)
        self.assertNotIn(b"Registered Open Workshop", open_page.data)
        self.assertRegex(
            open_page.data.decode(),
            r"<span>Open Spots</span></span>\s*<span class=\"sidebar-count\">1</span>",
        )

        all_page = client.get("/events?view=all")
        self.assertIn(b"Registered Open Workshop", all_page.data)
        self.assertIn(b"Unregistered Open Seminar", all_page.data)

        registered_page = client.get("/events?view=registered")
        self.assertIn(b"Registered Open Workshop", registered_page.data)
        self.assertNotIn(b"Unregistered Open Seminar", registered_page.data)
        starred_page = client.get("/events?view=starred")
        for listing_page in (all_page, registered_page, starred_page):
            self.assertIn(b"View Details", listing_page.data)
            self.assertIn(b'class="star-event-form"', listing_page.data)
            self.assertNotIn(b"btn-event-cancel-sm", listing_page.data)
            self.assertNotIn(b"/events/1/cancel", listing_page.data)

        details_page = client.get("/events/1")
        self.assertIn(b"Cancel Registration", details_page.data)

        cancel_response = client.post(
            "/events/1/cancel",
            data={"_csrf_token": csrf},
        )
        self.assertEqual(cancel_response.status_code, 302)

        open_page_after_cancel = client.get("/events?view=open")
        self.assertIn(b"Registered Open Workshop", open_page_after_cancel.data)
        self.assertIn(b"Unregistered Open Seminar", open_page_after_cancel.data)
        self.assertRegex(
            open_page_after_cancel.data.decode(),
            r"<span>Open Spots</span></span>\s*<span class=\"sidebar-count\">2</span>",
        )

    def test_student_can_star_and_unstar_event_from_events_list(self):
        with app.app_context():
            db.session.add(
                Event(
                    id=1,
                    event_name="Systems Workshop",
                    organizer="Engineering Society",
                    location="Room 12",
                    date=date.today() + timedelta(days=1),
                    start_time=time_of_day(10),
                    end_time=time_of_day(12),
                    capacity=25,
                    category="Workshop",
                )
            )
            db.session.commit()

        client = app.test_client()
        self.login(client)
        events_page = client.get("/events")
        self.assertIn(b"Add Systems Workshop to starred events", events_page.data)
        with client.session_transaction() as auth_session:
            csrf = auth_session["_csrf_token"]

        self.assertEqual(client.post("/events/1/star").status_code, 400)
        response = client.post(
            "/events/1/star",
            data={"_csrf_token": csrf},
        )
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            self.assertIsNotNone(
                StarredEvent.query.filter_by(profile_id=1, event_id=1).first()
            )

        starred_page = client.get("/events")
        self.assertIn(b"aria-pressed=\"true\"", starred_page.data)
        response = client.post(
            "/events/1/star",
            data={"_csrf_token": csrf},
        )
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            self.assertIsNone(
                StarredEvent.query.filter_by(profile_id=1, event_id=1).first()
            )

    def test_ta_can_manage_only_matching_department_labs(self):
        with app.app_context():
            profile = db.session.get(Profile, 1)
            profile.role = "ta:CSE"
            db.session.add_all(
                [
                    Lab(
                        id=1,
                        name="CSE Lab",
                        department="CSE",
                        capacity=20,
                        room="101",
                    ),
                    Lab(
                        id=2,
                        name="EEC Lab",
                        department="EEC",
                        capacity=20,
                        room="102",
                    ),
                ]
            )
            db.session.commit()

        client = app.test_client()
        self.login(client)
        labs_page = client.get("/labs")
        self.assertEqual(labs_page.status_code, 200)
        self.assertIn(b"Manage Labs", labs_page.data)
        self.assertIn(b"labs-admin.css", labs_page.data)
        css_response = client.get("/static/app/css/labs-admin.css")
        self.assertEqual(css_response.status_code, 200)
        self.assertIn(b"body.labs-admin .nav-link", css_response.data)
        self.assertIn(b"padding: 0.65rem 1rem;", css_response.data)
        self.assertIn(b"gap: 4px;", css_response.data)
        css_response.close()
        self.assertEqual(client.get("/labs/1/edit").status_code, 200)
        with client.session_transaction() as auth_session:
            csrf = auth_session["_csrf_token"]

        denied = client.post(
            "/labs/2/update",
            data={
                "name": "Changed EEC Lab",
                "room": "102",
                "capacity": "20",
                "status": "available",
                "_csrf_token": csrf,
            },
        )
        self.assertEqual(denied.status_code, 403)

        response = client.post(
            "/labs",
            data={
                "name": "Created by CSE TA",
                "room": "103",
                "capacity": "15",
                "status": "available",
                "department": "EEC",
                "_csrf_token": csrf,
            },
        )
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            lab = Lab.query.filter_by(name="Created by CSE TA").one()
            self.assertEqual(lab.department, "CSE")

    def test_admin_can_create_edit_lab_and_manage_slots(self):
        with app.app_context():
            profile = db.session.get(Profile, 1)
            profile.role = "admin"
            db.session.commit()

        client = app.test_client()
        self.login(client)
        new_lab_page = client.get("/labs/new")
        self.assertEqual(new_lab_page.status_code, 200)
        with client.session_transaction() as auth_session:
            csrf = auth_session["_csrf_token"]

        response = client.post(
            "/labs",
            data={
                "name": "Design Lab",
                "room": "B-204",
                "capacity": "20",
                "status": "available",
                "department": "CSE",
                "_csrf_token": csrf,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/labs/1/saved", response.location)
        self.assertIn(b"Lab created.", client.get(response.location).data)

        edit_page = client.get("/labs/1/edit")
        self.assertEqual(edit_page.status_code, 200)
        self.assertIn(b"Design Lab", edit_page.data)
        self.assertIn(b'name="notify_students"', edit_page.data)
        manage_page = client.get("/labs")
        self.assertEqual(manage_page.status_code, 200)
        self.assertIn(b'class="ev-sidebar workspace-sidebar sidebar-drawer-panel"', manage_page.data)
        self.assertIn(b"Lab Management", manage_page.data)
        self.assertIn(b"Add Lab", manage_page.data)
        self.assertIn(b"All Departments", manage_page.data)
        self.assertIn(b"All Statuses", manage_page.data)
        self.assertIn(b"Lab Management", manage_page.data)
        self.assertLess(
            manage_page.data.index(b">Available</span>"),
            manage_page.data.index(b">All Labs</span>"),
        )
        self.assertRegex(
            manage_page.data.decode(),
            r'<a\s+href="/labs\?view=available[^"]*"\s+class="sidebar-item active"',
        )
        self.assertIn(b"My Reservations", manage_page.data)
        self.assertNotIn(b"My Bookings", manage_page.data)
        self.assertIn(b'class="btn-post-sidebar">+ Add Lab', manage_page.data)
        self.assertNotIn(
            b'<span aria-hidden="true">\xef\xbc\x8b</span><span>Add Lab',
            manage_page.data,
        )
        self.assertIn(b"Available", manage_page.data)
        self.assertIn(b"Maintenance", manage_page.data)
        self.assertIn(b"Closed", manage_page.data)
        self.assertNotIn(b'class="lab-pills"', manage_page.data)
        self.assertNotIn(b'class="lab-pill"', manage_page.data)
        self.assertIn(b'class="lab-search workspace-search"', manage_page.data)
        self.assertIn(b'class="page-head workspace-header"', manage_page.data)
        self.assertIn(b'class="ev-workspace workspace-grid"', manage_page.data)
        self.assertNotIn(
            b'class="sidebar-drawer-action">+ Add Lab',
            manage_page.data,
        )
        closed_page = client.get("/labs?status=closed")
        self.assertEqual(closed_page.status_code, 200)
        self.assertNotIn(b"Design Lab", closed_page.data)
        old_bookings_page = client.get("/labs/bookings")
        self.assertEqual(old_bookings_page.status_code, 302)
        self.assertEqual(old_bookings_page.location, "/labs?view=mine")
        self.assertIn(b"events.css", manage_page.data)
        response = client.post(
            "/labs/1/update",
            data={
                "name": "Design and Computing Lab",
                "room": "B-204",
                "capacity": "20",
                "status": "available",
                "department": "CSE",
                "_csrf_token": csrf,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/labs/1/saved", response.location)
        self.assertIn(b"Lab updated.", client.get(response.location).data)

        response = client.post(
            "/labs/1/slots",
            data={
                "date": "2026-12-20",
                "start_time": "09:00",
                "end_time": "10:00",
                "capacity": "10",
                "availability": "available",
                "_csrf_token": csrf,
            },
        )
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            lab = Lab.query.filter_by(name="Design and Computing Lab").one()
            slot = LabSlot.query.filter_by(lab_id=lab.id).one()
            lab_id = lab.id
            slot_id = slot.id
        self.assertIn(f"/labs/{lab_id}/saved?slot_id={slot_id}", response.location)

        edit_slot = client.get(
            f"/labs/{lab_id}/edit?slot_id={slot_id}"
        )
        self.assertEqual(edit_slot.status_code, 200)
        self.assertIn(b"Edit slot", edit_slot.data)
        self.assertIn(b'name="notify_students"', edit_slot.data)
        response = client.post(
            f"/labs/{lab_id}/slots/{slot_id}/update",
            data={
                "date": "2026-12-21",
                "start_time": "10:00",
                "end_time": "11:00",
                "capacity": "12",
                "availability": "unavailable",
                "_csrf_token": csrf,
            },
        )
        self.assertEqual(response.status_code, 302)
        saved_page = client.get(response.location)
        self.assertEqual(saved_page.status_code, 200)
        self.assertIn(b"Changes saved", saved_page.data)
        with app.app_context():
            slot = db.session.get(LabSlot, slot_id)
            self.assertEqual(slot.date.isoformat(), "2026-12-21")
            self.assertFalse(slot.is_active)

    def test_lab_and_slot_update_notifications_target_only_active_students(self):
        with app.app_context():
            profile = db.session.get(Profile, 1)
            profile.role = "admin"
            db.session.add_all(
                [
                    Profile(
                        id=2,
                        name="Active Student",
                        primary_email="active-lab@example.com",
                        password_hash=generate_password_hash("password123"),
                        department="Testing",
                    ),
                    Profile(
                        id=3,
                        name="Cancelled Student",
                        primary_email="cancelled-lab@example.com",
                        password_hash=generate_password_hash("password123"),
                        department="Testing",
                    ),
                    Profile(
                        id=4,
                        name="Admin",
                        primary_email="admin-lab@example.com",
                        password_hash=generate_password_hash("password123"),
                        role="admin",
                        department="Testing",
                    ),
                ]
            )
            lab = Lab(
                name="Notification Lab",
                department="CSE",
                capacity=20,
                room="101",
            )
            db.session.add(lab)
            db.session.flush()
            slot = LabSlot(
                lab_id=lab.id,
                date=date(2026, 12, 20),
                start_time=time_of_day(10, 0),
                end_time=time_of_day(12, 0),
                capacity=10,
            )
            db.session.add(slot)
            db.session.flush()
            db.session.add_all(
                [
                    LabReservation(profile_id=2, slot_id=slot.id),
                    LabReservation(
                        profile_id=3,
                        slot_id=slot.id,
                        status="cancelled",
                    ),
                    LabReservation(profile_id=4, slot_id=slot.id),
                ]
            )
            db.session.commit()
            lab_id = lab.id
            slot_id = slot.id

        client = app.test_client()
        self.login(client)
        csrf = self.csrf_token(client, f"/labs/{lab_id}/edit")

        with patch("services.notifications.send_push_notification") as send_push:
            lab_response = client.post(
                f"/labs/{lab_id}/update",
                data={
                    "name": "Notification Lab",
                    "room": "102",
                    "capacity": "20",
                    "status": "available",
                    "department": "CSE",
                    "notify_students": "on",
                    "_csrf_token": csrf,
                },
            )
            slot_response = client.post(
                f"/labs/{lab_id}/slots/{slot_id}/update",
                data={
                    "date": "2026-12-21",
                    "start_time": "11:00",
                    "end_time": "13:00",
                    "capacity": "10",
                    "availability": "available",
                    "notify_students": "on",
                    "_csrf_token": csrf,
                },
            )

        self.assertEqual(lab_response.status_code, 302)
        self.assertEqual(slot_response.status_code, 302)
        self.assertIn(
            b"notification sent to 1 registered student",
            client.get(lab_response.location).data,
        )
        self.assertIn(
            b"notification sent to 1 registered student",
            client.get(slot_response.location).data,
        )
        self.assertEqual(send_push.call_count, 2)
        self.assertEqual(
            [call.args[0] for call in send_push.call_args_list],
            [2, 2],
        )
        with app.app_context():
            notifications = Notification.query.filter_by(profile_id=2).order_by(
                Notification.id
            ).all()
            self.assertEqual(
                [notification.title for notification in notifications],
                ["Lab updated", "Lab slot updated"],
            )
            self.assertIn("room changed to 102", notifications[0].description)
            self.assertIn("date changed to", notifications[1].description)
            self.assertEqual(notifications[0].url, f"/labs/{lab_id}")
            self.assertEqual(Notification.query.filter_by(profile_id=3).count(), 0)
            self.assertEqual(Notification.query.filter_by(profile_id=4).count(), 0)

    def test_event_manager_can_create_events_but_student_cannot_manage_them(self):
        with app.app_context():
            profile = db.session.get(Profile, 1)
            profile.role = "event_manager"
            db.session.add(
                Profile(
                    id=2,
                    name="Test Student Two",
                    primary_email="student2@example.com",
                    password_hash=generate_password_hash("password123"),
                    department="Testing",
                )
            )
            db.session.commit()

        student_client = app.test_client()
        self.login(student_client, email="student2@example.com")
        self.assertEqual(student_client.get("/events/manage/").status_code, 403)
        self.assertEqual(student_client.get("/events").status_code, 200)

        manager_client = app.test_client()
        self.login(manager_client)
        events_page = manager_client.get("/events")
        self.assertEqual(events_page.status_code, 302)
        self.assertEqual(events_page.location, "/events/manage/")
        self.assertEqual(
            manager_client.get("/events/1").location,
            "/events/manage/",
        )
        managed_events_page = manager_client.get("/events/manage/")
        self.assertLess(
            managed_events_page.data.index(b"Open Spots"),
            managed_events_page.data.index(b"All Events"),
        )
        self.assertRegex(
            managed_events_page.data.decode(),
            r'class="sidebar-item active">\s*<span class="sidebar-item-left">.*?<span>Open Spots</span>',
        )
        new_event_page = manager_client.get("/events/manage/new")
        self.assertEqual(new_event_page.status_code, 200)
        self.assertIn(b"events-admin.css", new_event_page.data)
        self.assertIn(
            b'href="/events/manage/"',
            new_event_page.data,
        )
        self.assertNotIn(b">Manage Events</a>", new_event_page.data)
        self.assertIn(b"Add event", new_event_page.data)
        self.assertIn(b'class="ev-sidebar workspace-sidebar sidebar-drawer-panel"', manager_client.get("/events/manage/").data)
        self.assertIn(b"Event Management", manager_client.get("/events/manage/").data)
        self.assertIn(b"Add Event", manager_client.get("/events/manage/").data)
        self.assertIn(b"All Categories", manager_client.get("/events/manage/").data)
        self.assertIn(b"My Registrations", manager_client.get("/events/manage/").data)
        self.assertIn(b"Starred Events", manager_client.get("/events/manage/").data)
        self.assertIn(b"Open Spots", manager_client.get("/events/manage/").data)
        self.assertIn(b"Ended Events", manager_client.get("/events/manage/").data)
        self.assertIn(b'class="btn-post-sidebar">+ Add Event', manager_client.get("/events/manage/").data)
        self.assertNotIn(
            b'<span aria-hidden="true">\xef\xbc\x8b</span><span>Add Event',
            manager_client.get("/events/manage/").data,
        )
        self.assertNotIn(b'class="pills"', manager_client.get("/events/manage/").data)
        self.assertNotIn(b'class="pill"', manager_client.get("/events/manage/").data)
        self.assertIn(b'class="search workspace-search"', manager_client.get("/events/manage/").data)
        self.assertIn(b'class="page-head workspace-header"', manager_client.get("/events/manage/").data)
        self.assertIn(b'class="ev-workspace workspace-grid"', manager_client.get("/events/manage/").data)
        self.assertNotIn(
            b'class="sidebar-drawer-action">+ Add Event',
            manager_client.get("/events/manage/").data,
        )
        self.assertIn(b"events.css", manager_client.get("/events/manage/").data)
        self.assertIn(b'name="category"', new_event_page.data)
        self.assertIn(b'role="combobox"', new_event_page.data)
        self.assertNotIn(b"<datalist", new_event_page.data)
        self.assertIn(b'name="registration_status"', new_event_page.data)
        self.assertIn(b'type="hidden"', new_event_page.data)
        self.assertIn(b'id="registration_status_trigger"', new_event_page.data)
        self.assertNotIn(b'<select id="registration_status"', new_event_page.data)
        css_response = manager_client.get("/static/app/css/events-admin.css")
        self.assertEqual(css_response.status_code, 200)
        self.assertIn(b"body.events-admin .nav-link", css_response.data)
        self.assertIn(b"padding: 0.65rem 1rem;", css_response.data)
        self.assertIn(b"gap: 4px;", css_response.data)
        script_response = manager_client.get(
            "/static/app/js/event-category-combobox.js"
        )
        self.assertEqual(script_response.status_code, 200)
        registration_script = manager_client.get(
            "/static/app/js/event-registration-dropdown.js"
        )
        self.assertEqual(registration_script.status_code, 200)
        with manager_client.session_transaction() as auth_session:
            csrf = auth_session["_csrf_token"]

        response = manager_client.post(
            "/events/manage/",
            data={
                "event_name": "Systems Workshop",
                "organizer": "Engineering Society",
                "location": "Room 12",
                "category": "Workshop",
                "date": "2026-12-01",
                "start_time": "10:00",
                "end_time": "12:00",
                "capacity": "25",
                "registration_status": "open",
                "agenda": "Intro",
                "_csrf_token": csrf,
            },
        )
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            event = Event.query.filter_by(event_name="Systems Workshop").one()
            event_id = event.id
        self.assertEqual(
            response.location,
            f"/events/manage/{event_id}/saved",
        )
        self.assertEqual(
            manager_client.post(f"/events/{event_id}").location,
            "/events/manage/",
        )

        saved_page = manager_client.get(response.location)
        self.assertEqual(saved_page.status_code, 200)
        self.assertIn(b"Event created.", saved_page.data)

        edit_page = manager_client.get(f"/events/manage/{event_id}/edit")
        self.assertEqual(edit_page.status_code, 200)
        self.assertIn(b"Systems Workshop", edit_page.data)
        self.assertIn(b'name="notify_students"', edit_page.data)

        response = manager_client.post(
            f"/events/manage/{event_id}",
            data={
                "event_name": "Systems Workshop Updated",
                "organizer": "Engineering Society",
                "location": "Room 12",
                "category": "Workshop",
                "date": "2026-12-01",
                "start_time": "10:00",
                "end_time": "12:00",
                "capacity": "25",
                "registration_status": "open",
                "agenda": "Intro",
                "_csrf_token": csrf,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(f"/events/manage/{event_id}/saved", response.location)
        self.assertIn(
            b"Event updated.",
            manager_client.get(response.location).data,
        )

        manage_page = manager_client.get("/events/manage/")
        self.assertEqual(manage_page.status_code, 200)
        self.assertIn(b"Systems Workshop Updated", manage_page.data)
        with app.app_context():
            event = Event.query.filter_by(
                event_name="Systems Workshop Updated"
            ).one()
            self.assertEqual(event.organizer, "Engineering Society")

    def test_event_update_without_notification_checkbox_sends_nothing(self):
        with app.app_context():
            profile = db.session.get(Profile, 1)
            profile.role = "event_manager"
            db.session.add(
                Profile(
                    id=2,
                    name="Registered Student",
                    primary_email="registered@example.com",
                    password_hash=generate_password_hash("password123"),
                    department="Testing",
                )
            )
            event = Event(
                event_name="Notification Test",
                organizer="Student Hub",
                location="Room 1",
                date=date(2026, 12, 20),
                start_time=time_of_day(10, 0),
                end_time=time_of_day(12, 0),
                category="Workshop",
            )
            db.session.add(event)
            db.session.flush()
            db.session.add(
                EventReservation(profile_id=2, event_id=event.id)
            )
            db.session.commit()
            event_id = event.id

        client = app.test_client()
        self.login(client)
        csrf = self.csrf_token(client, f"/events/manage/{event_id}/edit")

        with patch("services.notifications.send_push_notification") as send_push:
            response = client.post(
                f"/events/manage/{event_id}",
                data={
                    "event_name": "Notification Test",
                    "organizer": "Student Hub",
                    "location": "Room 2",
                    "category": "Workshop",
                    "date": "2026-12-20",
                    "start_time": "10:00",
                    "end_time": "12:00",
                    "registration_status": "open",
                    "_csrf_token": csrf,
                },
            )

        self.assertEqual(response.status_code, 302)
        send_push.assert_not_called()
        with app.app_context():
            self.assertEqual(Notification.query.filter_by(profile_id=2).count(), 0)

    def test_event_update_notification_targets_only_active_student_registrations(self):
        with app.app_context():
            profile = db.session.get(Profile, 1)
            profile.role = "event_manager"
            db.session.add_all(
                [
                    Profile(
                        id=2,
                        name="Active Student",
                        primary_email="active@example.com",
                        password_hash=generate_password_hash("password123"),
                        department="Testing",
                    ),
                    Profile(
                        id=3,
                        name="Cancelled Student",
                        primary_email="cancelled@example.com",
                        password_hash=generate_password_hash("password123"),
                        department="Testing",
                    ),
                    Profile(
                        id=4,
                        name="Event Manager",
                        primary_email="manager2@example.com",
                        password_hash=generate_password_hash("password123"),
                        role="event_manager",
                        department="Testing",
                    ),
                ]
            )
            event = Event(
                event_name="Notification Test",
                organizer="Student Hub",
                location="Room 1",
                date=date(2026, 12, 20),
                start_time=time_of_day(10, 0),
                end_time=time_of_day(12, 0),
                category="Workshop",
            )
            db.session.add(event)
            db.session.flush()
            db.session.add_all(
                [
                    EventReservation(profile_id=2, event_id=event.id),
                    EventReservation(
                        profile_id=3,
                        event_id=event.id,
                        status="cancelled",
                    ),
                    EventReservation(profile_id=4, event_id=event.id),
                ]
            )
            db.session.commit()
            event_id = event.id

        client = app.test_client()
        self.login(client)
        csrf = self.csrf_token(client, f"/events/manage/{event_id}/edit")

        with patch("services.notifications.send_push_notification") as send_push:
            response = client.post(
                f"/events/manage/{event_id}",
                data={
                    "event_name": "Notification Test",
                    "organizer": "Student Hub",
                    "location": "Room 2",
                    "category": "Workshop",
                    "date": "2026-12-20",
                    "start_time": "10:00",
                    "end_time": "12:00",
                    "registration_status": "open",
                    "notify_students": "on",
                    "_csrf_token": csrf,
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertIn(
            b"notification sent to 1 registered student",
            client.get(response.location).data,
        )
        send_push.assert_called_once()
        self.assertEqual(send_push.call_args.args[0], 2)
        with app.app_context():
            notification = Notification.query.filter_by(profile_id=2).one()
            self.assertEqual(notification.title, "Event updated")
            self.assertIn("location changed to Room 2", notification.description)
            self.assertEqual(
                notification.url,
                f"/events/{event_id}",
            )
            self.assertEqual(Notification.query.filter_by(profile_id=3).count(), 0)
            self.assertEqual(Notification.query.filter_by(profile_id=4).count(), 0)


if __name__ == "__main__":
    unittest.main()
