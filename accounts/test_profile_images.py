import io

from PIL import Image
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase

from billing.models import BillingCustomer, Subscription
from discussions.tests.test_image_delivery import temporary_media_root

from .forms import ProfileForm, ProfileSettingsForm
from .profile_images import PROFILE_GIF_MAX_FRAMES, PROFILE_IMAGE_MAX_BYTES, process_profile_image


def image_upload(image_format="PNG", name="picture.png", mode="RGB"):
    output = io.BytesIO()
    Image.new(mode, (120, 80)).save(output, format=image_format)
    return SimpleUploadedFile(name, output.getvalue(), content_type="application/octet-stream")


def animated_gif(name='animation.gif', frame_count=3):
    frames = [Image.new('RGB', (120, 80), ('red', 'blue', 'green')[index % 3]) for index in range(frame_count)]
    output = io.BytesIO()
    frames[0].save(output, format='GIF', save_all=True, append_images=frames[1:], duration=100, loop=0)
    return SimpleUploadedFile(name, output.getvalue(), content_type='application/octet-stream')


class ProfileImageProcessingTests(SimpleTestCase):
    def test_supported_formats_and_jfif_are_normalized_by_content(self):
        for image_format, name in (("JPEG", "photo.jfif"), ("PNG", "picture.png"),
                                   ("WEBP", "picture.webp"), ("AVIF", "picture.avif"),
                                   ("BMP", "picture.bmp")):
            with self.subTest(image_format=image_format):
                upload = image_upload(image_format, name)
                result = process_profile_image(upload, image_kind="avatar")
                self.assertTrue(result.name.endswith(".webp"))
                with Image.open(result) as saved:
                    self.assertEqual(saved.format, "WEBP")
                    self.assertEqual(saved.size, (120, 80))
                self.assertEqual(upload.tell(), 0)

    def test_cmyk_jpeg_and_transparent_png_are_supported(self):
        for image_format, mode, expected in (("JPEG", "CMYK", "RGB"), ("PNG", "RGBA", "RGBA")):
            with self.subTest(mode=mode):
                result = process_profile_image(image_upload(image_format, mode=mode), image_kind="avatar")
                with Image.open(result) as saved:
                    self.assertEqual(saved.mode, expected)

    def test_phone_photo_exif_rotation_is_preserved(self):
        buffer = io.BytesIO()
        image = Image.new("RGB", (120, 80))
        exif = image.getexif()
        exif[274] = 6
        image.save(buffer, format="JPEG", exif=exif)
        upload = SimpleUploadedFile("phone.jpg", buffer.getvalue())
        with Image.open(process_profile_image(upload, image_kind="avatar")) as saved:
            self.assertEqual(saved.size, (80, 120))

    def test_invalid_files_and_unsupported_formats_are_rejected(self):
        for upload in (SimpleUploadedFile("fake.avif", b"<script>alert(1)</script>"),
                       image_upload("TIFF", "photo.tif")):
            with self.subTest(name=upload.name), self.assertRaises(ValidationError):
                process_profile_image(upload, image_kind="avatar")

    def test_existing_size_limit_is_preserved(self):
        upload = image_upload()
        upload.size = PROFILE_IMAGE_MAX_BYTES + 1
        with self.assertRaises(ValidationError):
            process_profile_image(upload, image_kind="avatar")


class ProfileImageFormTests(TestCase):
    def test_new_formats_work_through_django_image_validation(self):
        user = User.objects.create_user(username="image-reader")
        for image_format, name in (("JPEG", "phone.jfif"), ("AVIF", "phone.avif"), ("BMP", "picture.bmp")):
            with self.subTest(image_format=image_format):
                form = ProfileForm(
                    {"display_name": "Reader", "accent_color": "#ffd100", "theme_preference": "system"},
                    {"profile_image_file": image_upload(image_format, name)},
                    instance=user.profile, user=user,
                )
                self.assertTrue(form.is_valid(), form.errors)
                self.assertTrue(form.cleaned_data["profile_image_file"].name.endswith(".webp"))
                self.assertIn(".jfif", form.fields["profile_image_file"].widget.attrs["accept"])
                self.assertIn("image/avif", form.fields["banner_image_file"].widget.attrs["accept"])


class PremiumProfileGifTests(TestCase):
    def setUp(self):
        media = self.settings(MEDIA_ROOT=temporary_media_root(self))
        media.enable()
        self.addCleanup(media.disable)
        self.user = User.objects.create_user(username='animated-profile')
        customer = BillingCustomer.objects.create(user=self.user, provider_customer_id='cus_profile_gif_test')
        self.subscription = Subscription.objects.create(customer=customer, provider_subscription_id='sub_profile_gif_test',
                                                        plan=Subscription.Plan.PREMIUM, status=Subscription.Status.ACTIVE)

    def form(self, form_class, field, upload):
        return form_class({'display_name': 'Animated profile', 'accent_color': '#ffd100',
                           'premium_name_color': '#ffd100', 'theme_preference': 'system'},
                          {field: upload}, instance=self.user.profile, user=self.user)

    def test_premium_avatar_and_banner_keep_their_animation_in_both_forms(self):
        for form_class in (ProfileForm, ProfileSettingsForm):
            for field in ('profile_image_file', 'banner_image_file'):
                with self.subTest(form=form_class.__name__, field=field):
                    form = self.form(form_class, field, animated_gif())
                    self.assertTrue(form.is_valid(), form.errors)
                    profile = form.save()
                    profile.refresh_from_db()
                    saved = getattr(profile, field)
                    self.assertTrue(saved.name.endswith('.gif'))
                    with saved.open('rb') as handle, Image.open(handle) as image:
                        self.assertEqual(image.n_frames, 3)
                        self.assertEqual(image.size, (120, 80))
                        self.assertEqual(image.info['loop'], 0)
                        image.seek(2)
                        self.assertEqual(image.info['duration'], 100)
                    self.assertIn('image/gif', form.fields[field].widget.attrs['accept'])
                    source = profile.profile_image_src if field == 'profile_image_file' else profile.banner_image_src
                    self.assertEqual(source, saved.url)

    def test_real_gif_with_wrong_extension_is_saved_as_gif(self):
        form = self.form(ProfileForm, 'profile_image_file', animated_gif('download.jpg'))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(form.save().profile_image_file.name.endswith('.gif'))

    def test_badge_only_or_expired_premium_does_not_enable_gif_uploads(self):
        for plan, status in [(Subscription.Plan.BADGE, Subscription.Status.ACTIVE),
                             (Subscription.Plan.PREMIUM, Subscription.Status.CANCELED)]:
            self.subscription.plan, self.subscription.status = plan, status
            self.subscription.save()
            self.user = User.objects.get(pk=self.user.pk)
            for field in ('profile_image_file', 'banner_image_file'):
                with self.subTest(plan=plan, status=status, field=field):
                    form = self.form(ProfileSettingsForm, field, animated_gif())
                    self.assertFalse(form.is_valid())
                    self.assertIn(field, form.errors)
                    self.assertNotIn('image/gif', form.fields[field].widget.attrs['accept'])

    def test_oversized_and_overly_complex_gifs_have_field_errors(self):
        too_large = animated_gif()
        too_large.size = PROFILE_IMAGE_MAX_BYTES + 1
        for upload in [too_large, animated_gif(frame_count=PROFILE_GIF_MAX_FRAMES + 1)]:
            with self.subTest(name=upload.name, size=upload.size):
                form = self.form(ProfileForm, 'profile_image_file', upload)
                self.assertFalse(form.is_valid())
                self.assertIn('profile_image_file', form.errors)
