import json
from decimal import Decimal
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from users.models import Transaction, UserPlan
from tasks.models import PixabayImageCache, PixabayVideoCache, Task
from tasks.views import TaskViewSet, get_required_video_watch_seconds
from plan.models import PlanDefinition
from referrals.models import ReferralEarning, ReferralSystem
from django.utils import timezone
from unittest.mock import MagicMock, patch

User = get_user_model()


class TaskFlowTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='freeflowuser',
            email='freeflow@example.com',
            password='testpass123'
        )
        UserPlan.objects.get_or_create(
            user=self.user,
            defaults={
                'plan_name': 'Free',
                'is_active': True,
                'daily_tasks': 6,
                'bonus_percentage': 0,
                'weekly_withdrawal_limit': 5
            }
        )
        self.client.force_authenticate(self.user)

    def test_video_watch_time_scales_with_duration_and_respects_limits(self):
        self.assertEqual(get_required_video_watch_seconds(12), 5)
        self.assertEqual(get_required_video_watch_seconds(100), 20)
        self.assertEqual(get_required_video_watch_seconds(200), 30)

    def test_completed_task_credits_referral_commission_in_rise_based_on_current_plan(self):
        PlanDefinition.objects.update_or_create(
            name='Pro',
            defaults={
                'slug': 'pro',
                'price': 16.99,
                'is_free': False,
                'is_active': True,
                'min_referrals': 4,
                'commission_percentage': 12,
            },
        )
        referrer = User.objects.create_user(
            username='referrer-pro',
            email='referrer-pro@example.com',
            password='testpass123',
            plan_name='Pro',
        )
        referrer.user_plan.plan_name = 'Pro'
        referrer.user_plan.is_active = True
        referrer.user_plan.activate_plan()
        referrer_system = ReferralSystem.objects.create(user=referrer)
        ReferralSystem.objects.create(user=self.user, referred_by=referrer)
        task = Task.objects.create(
            user=self.user,
            task_type='video',
            boost_reward=10,
            description='Video de prueba',
        )

        self.assertTrue(task.complete_task())

        referrer.refresh_from_db()
        referrer_system.refresh_from_db()
        earning = ReferralEarning.objects.get(
            referral_system=referrer_system,
            referred_user=self.user,
        )
        transaction = Transaction.objects.get(user=referrer, transaction_type='reward')
        self.assertEqual(earning.amount, Decimal('1.20'))
        self.assertEqual(earning.commission_rate, Decimal('0.12'))
        self.assertEqual(referrer.earned_boost, Decimal('1.20'))
        self.assertEqual(referrer.boost_balance, Decimal('1.20'))
        self.assertEqual(referrer_system.total_referral_earnings, Decimal('1.20'))
        self.assertEqual(transaction.boost_amount, Decimal('1.20'))
        self.assertEqual(transaction.usdt_amount, Decimal('0.00'))

    @patch('tasks.views.TaskViewSet.get_pixabay_video_tasks', return_value=[])
    @patch('tasks.views.TaskViewSet.get_youtube_video_tasks', return_value=[])
    def test_free_plan_daily_tasks_use_only_videos_and_surveys(self, get_videos, get_pixabay):
        user_plan = self.user.user_plan
        user_plan.plan_name = 'Free'
        user_plan.daily_tasks = 3
        user_plan.is_active = True
        user_plan.daily_tasks_generated_on = None
        user_plan.save()

        response = self.client.get('/api/tasks/tasks/daily_tasks/')

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        tasks = payload['tasks']

        self.assertEqual(len(tasks), 3)
        task_types = [task['task_type'] for task in tasks]
        self.assertTrue(task_types)
        self.assertTrue(set(task_types).issubset({'video', 'survey'}))
        get_videos.assert_called_once()
        get_pixabay.assert_called_once()

    def test_daily_tasks_response_includes_plan_task_types(self):
        PlanDefinition.objects.update_or_create(
            name='Free',
            defaults={
                'slug': 'free',
                'price': 0,
                'is_free': True,
                'recommended': False,
                'is_active': True,
                'task_types': 'profile\nreferral\ndashboard',
                'features': 'Más tareas diarias\nBonos mejorados',
                'daily_tasks': 6,
                'bonus_percentage': 0,
                'weekly_withdrawal_limit': 5,
            },
        )

        response = self.client.get('/api/tasks/tasks/daily_tasks/')
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn('plan_info', payload)
        self.assertIn('task_types', payload['plan_info'])
        self.assertListEqual(payload['plan_info']['task_types'], ['video', 'survey'])

    @patch('tasks.views.TaskViewSet.get_youtube_video_tasks')
    def test_paid_plan_daily_quota_refreshes_once_per_day_with_videos_as_the_majority(self, get_videos):
        self.user.plan_name = 'Pro'
        self.user.save(update_fields=['plan_name'])
        user_plan = self.user.user_plan
        user_plan.plan_name = 'Pro'
        user_plan.daily_tasks = 8
        user_plan.is_active = True
        user_plan.daily_tasks_generated_on = None
        user_plan.save()
        get_videos.side_effect = lambda _user, count: [
            {
                'task_type': 'video',
                'description': 'Video diario',
                'boost_reward': 5,
                'content_type': 'video',
                'content_url': f'https://www.youtube.com/watch?v=video{index}',
                'content_data': {
                    'duration': 20,
                    'original_duration': 40,
                    'video_id': f'video{index}',
                },
                'action_type': 'watch',
            }
            for index in range(count)
        ]

        first_response = self.client.get('/api/tasks/tasks/daily_tasks/')
        self.assertEqual(first_response.status_code, 200)
        first_tasks = first_response.json()['tasks']
        self.assertEqual(len(first_tasks), 8)
        self.assertEqual(sum(task['task_type'] == 'video' for task in first_tasks), 5)
        self.assertEqual(
            {task['content_data']['duration'] for task in first_tasks if task['task_type'] == 'video'},
            {8},
        )

        second_response = self.client.get('/api/tasks/tasks/daily_tasks/')
        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(len(second_response.json()['tasks']), 8)
        self.assertEqual(get_videos.call_count, 1)

        user_plan.refresh_from_db()
        user_plan.daily_tasks_generated_on = timezone.localdate() - timezone.timedelta(days=1)
        user_plan.save(update_fields=['daily_tasks_generated_on'])
        next_day_response = self.client.get('/api/tasks/tasks/daily_tasks/')

        self.assertEqual(next_day_response.status_code, 200)
        self.assertEqual(len(next_day_response.json()['tasks']), 8)
        self.assertEqual(get_videos.call_count, 2)

    def test_paid_plan_keeps_video_quota_and_fills_other_slots_with_surveys(self):
        self.user.plan_name = 'Pro'
        self.user.save(update_fields=['plan_name'])
        user_plan = self.user.user_plan
        user_plan.plan_name = 'Pro'
        user_plan.daily_tasks = 8
        user_plan.is_active = True
        user_plan.daily_tasks_generated_on = None
        user_plan.save()

        youtube_videos = [
            {
                'task_type': 'video',
                'description': 'Video diario',
                'boost_reward': 5,
                'content_type': 'video',
                'content_url': f'https://www.youtube.com/watch?v=yt{index}',
                'content_data': {'duration': 20, 'video_id': f'yt{index}', 'platform': 'YouTube'},
                'action_type': 'watch',
            }
            for index in range(5)
        ]
        pixabay_videos = [
            {
                'task_type': 'video',
                'description': 'Video de Pixabay',
                'boost_reward': 5,
                'content_type': 'video',
                'content_url': f'https://cdn.pixabay.com/video/sample{index}.mp4',
                'content_data': {
                    'duration': 20,
                    'video_id': f'pix{index}',
                    'platform': 'Pixabay',
                    'title': f'Video de prueba {index}',
                    'source_url': f'https://pixabay.com/videos/sample-{index}/',
                },
                'action_type': 'watch',
            }
            for index in range(2)
        ]
        with patch.object(
            TaskViewSet,
            'get_youtube_video_tasks',
            return_value=youtube_videos,
        ) as get_youtube, patch.object(
            TaskViewSet,
            'get_pixabay_video_tasks',
            return_value=pixabay_videos,
        ) as get_pixabay, patch.object(
            TaskViewSet,
            'get_pixabay_image_tasks',
            return_value=[],
        ) as get_pixabay_images:
            response = self.client.get('/api/tasks/tasks/daily_tasks/')

        self.assertEqual(response.status_code, 200)
        tasks = response.json()['tasks']
        videos = [
            task for task in tasks
            if task['task_type'] == 'video'
        ]
        surveys = [task for task in tasks if task['task_type'] == 'survey']
        self.assertEqual(len(tasks), 8)
        self.assertEqual(len(videos), 5)
        self.assertEqual(len(surveys), 3)
        self.assertSetEqual({task['task_type'] for task in tasks}, {'video', 'survey'})
        self.assertEqual(
            {task['content_data']['platform'] for task in videos},
            {'YouTube', 'Pixabay'},
        )
        self.assertEqual(
            sum(task['content_data']['platform'] == 'Pixabay' for task in videos),
            2,
        )
        self.assertEqual({float(task['boost_reward']) for task in videos}, {5.0})
        get_youtube.assert_called_once_with(self.user, 5)
        self.assertEqual(get_pixabay.call_args.args[1], 5)
        self.assertEqual(get_pixabay.call_count, 1)
        get_pixabay_images.assert_not_called()

    @patch('tasks.views.TaskViewSet.get_pixabay_video_tasks', return_value=[])
    @patch('tasks.views.TaskViewSet.get_youtube_video_tasks', return_value=[])
    def test_legacy_referral_tasks_are_not_returned_or_regenerated(self, get_videos, get_pixabay):
        self.user.plan_name = 'Free'
        self.user.save(update_fields=['plan_name'])
        user_plan = self.user.user_plan
        user_plan.plan_name = 'Free'
        user_plan.daily_tasks = 3
        user_plan.is_active = True
        user_plan.daily_tasks_generated_on = None
        user_plan.save()
        PlanDefinition.objects.filter(name='Free').update(
            task_types='referral\ndashboard',
            features='3 tareas diarias',
        )
        Task.objects.create(
            user=self.user,
            task_type='referral',
            description='Tarea antigua de referidos',
        )
        first_response = self.client.get('/api/tasks/tasks/daily_tasks/')
        self.assertEqual(first_response.status_code, 200)
        returned_types = {task['task_type'] for task in first_response.json()['tasks']}
        self.assertTrue(returned_types.issubset({'video', 'survey'}))
        self.assertFalse(Task.objects.filter(user=self.user, task_type='referral', status='pending').exists())
        get_videos.assert_called_once()
        get_pixabay.assert_called_once()

    @patch('tasks.views.TaskViewSet.get_pixabay_video_tasks', return_value=[])
    @patch('tasks.views.TaskViewSet.get_youtube_video_tasks', return_value=[])
    def test_existing_unsupported_tasks_are_replaced_with_video_and_survey_tasks(self, get_videos, get_pixabay):
        self.user.plan_name = 'Pro'
        self.user.save(update_fields=['plan_name'])
        user_plan = self.user.user_plan
        user_plan.plan_name = 'Pro'
        user_plan.daily_tasks = 8
        user_plan.is_active = True
        user_plan.daily_tasks_generated_on = timezone.localdate()
        user_plan.save()
        PlanDefinition.objects.filter(name='Pro').update(
            task_types='referral\ndashboard',
            features='8 tareas diarias',
        )
        previous_tasks = [
            Task.objects.create(
                user=self.user,
                task_type='dashboard',
                description='Tarea diaria anterior',
                expires_at=timezone.now() + timezone.timedelta(hours=12),
            )
            for _ in range(8)
        ]

        response = self.client.get('/api/tasks/tasks/daily_tasks/')

        self.assertEqual(response.status_code, 200)
        tasks = response.json()['tasks']
        self.assertEqual(len(tasks), 8)
        self.assertSetEqual({task['task_type'] for task in tasks}, {'survey'})
        self.assertFalse(
            Task.objects.filter(pk__in=[task.pk for task in previous_tasks]).exists()
        )
        get_videos.assert_called_once()
        get_pixabay.assert_called_once()

    @override_settings(PIXABAY_API_KEY='test-pixabay-key')
    @patch('tasks.views.urllib_request.urlopen')
    def test_pixabay_search_results_are_cached_for_24_hours(self, urlopen):
        response = urlopen.return_value.__enter__.return_value
        response.read.return_value = (
            b'{"hits":[{"id":123,"tags":"nature, lake","user":"creator",'
            b'"pageURL":"https://pixabay.com/videos/lake-123/",'
            b'"duration":12,"videos":{"medium":{"url":'
            b'"https://cdn.pixabay.com/video/lake.mp4"}}}]}'
        )
        viewset = TaskViewSet()

        first_result = viewset.get_pixabay_video_tasks(self.user, 1, 'nature')
        second_result = viewset.get_pixabay_video_tasks(self.user, 1, 'nature')

        self.assertEqual(len(first_result), 1)
        self.assertEqual(second_result[0]['content_data']['duration'], 5)
        self.assertEqual(second_result[0]['content_data']['platform'], 'Pixabay')
        self.assertEqual(second_result[0]['boost_reward'], 5)
        self.assertEqual(urlopen.call_count, 1)
        self.assertTrue(PixabayVideoCache.objects.filter(query='nature').exists())

    @override_settings(YOUTUBE_API_KEY='test-youtube-key')
    @patch('tasks.views.urllib_request.urlopen')
    def test_youtube_video_task_rewards_five_rise(self, urlopen):
        def api_response(payload):
            response = MagicMock()
            response.__enter__.return_value = response
            response.read.return_value = json.dumps(payload).encode('utf-8')
            return response

        urlopen.side_effect = [
            api_response({
                'items': [{
                    'id': {'videoId': 'abcdefghijk'},
                    'snippet': {'title': 'Video de prueba'},
                }],
            }),
            api_response({
                'items': [{
                    'id': 'abcdefghijk',
                    'contentDetails': {'duration': 'PT30S'},
                    'snippet': {'title': 'Video de prueba'},
                }],
            }),
        ]

        videos = TaskViewSet().get_youtube_video_tasks(self.user, 1)

        self.assertEqual(len(videos), 1)
        self.assertEqual(videos[0]['boost_reward'], 5.00)

    @override_settings(PIXABAY_API_KEY='test-pixabay-key')
    @patch('tasks.views.urllib_request.urlopen')
    def test_pixabay_image_search_results_are_cached_for_24_hours(self, urlopen):
        response = urlopen.return_value.__enter__.return_value
        response.read.return_value = (
            b'{"hits":[{"id":456,"tags":"mountain, nature","user":"creator",'
            b'"pageURL":"https://pixabay.com/photos/mountain-456/",'
            b'"webformatURL":"https://pixabay.com/get/mountain_640.jpg"}]}'
        )
        viewset = TaskViewSet()

        first_result = viewset.get_pixabay_image_tasks(self.user, 1, 'nature')
        second_result = viewset.get_pixabay_image_tasks(self.user, 1, 'nature')

        self.assertEqual(len(first_result), 1)
        self.assertEqual(second_result[0]['content_data']['media_type'], 'image')
        self.assertEqual(second_result[0]['content_data']['platform'], 'Pixabay')
        self.assertEqual(urlopen.call_count, 1)
        self.assertTrue(PixabayImageCache.objects.filter(query='nature').exists())

    @override_settings(PIXABAY_API_KEY='test-pixabay-key')
    @patch('tasks.views.urllib_request.urlopen')
    def test_empty_pixabay_image_results_are_retried_after_short_cache_window(self, urlopen):
        response = urlopen.return_value.__enter__.return_value
        response.read.return_value = b'{"hits":[]}'
        viewset = TaskViewSet()

        self.assertEqual(viewset.get_pixabay_image_tasks(self.user, 1, 'nature'), [])
        self.assertEqual(viewset.get_pixabay_image_tasks(self.user, 1, 'nature'), [])

        cached_result = PixabayImageCache.objects.get(query='nature')
        self.assertEqual(urlopen.call_count, 1)

        cached_result.fetched_at = timezone.now() - timezone.timedelta(minutes=6)
        cached_result.save(update_fields=['fetched_at'])
        self.assertEqual(viewset.get_pixabay_image_tasks(self.user, 1, 'nature'), [])
        self.assertEqual(urlopen.call_count, 2)

    def test_pixabay_images_can_be_reused_after_all_cached_images_were_used(self):
        cached_image = {
            'image_id': '456',
            'title': 'mountain, nature',
            'author': 'creator',
            'source_url': 'https://pixabay.com/photos/mountain-456/',
            'image_url': 'https://pixabay.com/get/mountain_640.jpg',
        }
        PixabayImageCache.objects.create(
            query='nature',
            images=[cached_image],
            fetched_at=timezone.now(),
        )
        Task.objects.create(
            user=self.user,
            task_type='like',
            description='Foto anterior',
            content_data={
                'platform': 'Pixabay',
                'media_type': 'image',
                'image_id': '456',
            },
        )

        result = TaskViewSet().get_pixabay_image_tasks(self.user, 1, 'nature')

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['content_data']['image_id'], '456')

    @patch('tasks.views.TaskViewSet.get_pixabay_video_tasks', return_value=[])
    @patch('tasks.views.TaskViewSet.get_youtube_video_tasks', return_value=[])
    def test_paid_plan_fills_the_quota_with_surveys_when_videos_are_unavailable(self, get_videos, get_pixabay):
        self.user.plan_name = 'Pro'
        self.user.save(update_fields=['plan_name'])
        user_plan = self.user.user_plan
        user_plan.plan_name = 'Pro'
        user_plan.daily_tasks = 8
        user_plan.is_active = True
        user_plan.daily_tasks_generated_on = timezone.localdate() - timezone.timedelta(days=1)
        user_plan.save()
        existing_task = Task.objects.create(
            user=self.user,
            task_type='video',
            description='Tarea pendiente anterior',
        )

        response = self.client.get('/api/tasks/tasks/daily_tasks/')

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        tasks = payload['tasks']
        self.assertEqual(len(tasks), 8)
        self.assertEqual(sum(task['task_type'] == 'video' for task in tasks), 0)
        self.assertEqual({task['task_type'] for task in tasks}, {'survey'})
        self.assertEqual(payload['plan_info']['video_tasks_expected'], 5)
        self.assertEqual(payload['plan_info']['video_tasks_available'], 0)
        self.assertFalse(Task.objects.filter(pk=existing_task.pk).exists())
        user_plan.refresh_from_db()
        self.assertEqual(user_plan.daily_tasks_generated_on, timezone.localdate())
        get_videos.assert_called_once()
        get_pixabay.assert_called_once()

    @patch('tasks.views.TaskViewSet.get_youtube_video_tasks')
    def test_paid_plan_uses_only_task_types_configured_for_that_plan(self, get_videos):
        self.user.plan_name = 'Pro'
        self.user.save(update_fields=['plan_name'])
        user_plan = self.user.user_plan
        user_plan.plan_name = 'Pro'
        user_plan.daily_tasks = 5
        user_plan.is_active = True
        user_plan.daily_tasks_generated_on = None
        user_plan.save()
        PlanDefinition.objects.filter(name='Pro').update(
            task_types='survey\nreview',
            features='5 tareas diarias',
        )

        response = self.client.get('/api/tasks/tasks/daily_tasks/')

        self.assertEqual(response.status_code, 200)
        tasks = response.json()['tasks']
        self.assertEqual(len(tasks), 5)
        self.assertSetEqual(
            {task['task_type'] for task in tasks},
            {'survey'},
        )
        self.assertEqual(response.json()['plan_info']['video_tasks_expected'], 0)
        get_videos.assert_not_called()

    @override_settings(PIXABAY_API_KEY=None)
    @patch('tasks.views.TaskViewSet.get_pixabay_image_tasks', return_value=[])
    @patch('tasks.views.TaskViewSet.get_pixabay_video_tasks', return_value=[])
    @patch('tasks.views.TaskViewSet.get_youtube_video_tasks')
    def test_missing_pixabay_images_are_reported_without_fake_goal_or_review_tasks(
        self,
        get_videos,
        get_pixabay_videos,
        get_images,
    ):
        self.user.plan_name = 'Pro'
        self.user.save(update_fields=['plan_name'])
        user_plan = self.user.user_plan
        user_plan.plan_name = 'Pro'
        user_plan.daily_tasks = 5
        user_plan.is_active = True
        user_plan.daily_tasks_generated_on = None
        user_plan.save()
        PlanDefinition.objects.filter(name='Pro').update(
            task_types='video\nlike\nreferral\ngoal\nreview\nsurvey',
            features='3 videos al día',
        )
        get_videos.return_value = [
            {
                'task_type': 'video',
                'description': 'Video de prueba',
                'boost_reward': 5.00,
                'content_type': 'video',
                'content_url': 'https://www.youtube.com/watch?v=abcdefghijk',
                'content_data': {'platform': 'YouTube', 'title': 'Video de prueba'},
                'action_type': 'watch',
            }
            for _ in range(3)
        ]

        response = self.client.get('/api/tasks/tasks/daily_tasks/')

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['plan_info']['task_types'], ['video', 'survey'])
        self.assertEqual(payload['plan_info']['pixabay_image_tasks_expected'], 0)
        self.assertEqual(payload['plan_info']['pixabay_image_tasks_available'], 0)
        self.assertFalse(payload['plan_info']['pixabay_api_configured'])
        self.assertTrue(
            {task['task_type'] for task in payload['tasks']}.issubset({'video', 'survey'})
        )
        self.assertFalse(
            Task.objects.filter(user=self.user, task_type__in=['goal', 'review']).exists()
        )
        self.assertFalse(
            any(task['task_type'] in ('goal', 'review') for task in payload['tasks'])
        )
        get_images.assert_not_called()
        get_pixabay_videos.assert_called_once()

    def test_profile_task_is_not_generated_when_profile_is_already_complete(self):
        self.user.bio = 'Perfil ya completo'
        self.user.country = 'Mexico'
        self.user.save()

        response = self.client.get('/api/tasks/tasks/daily_tasks/')

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        task_types = [task['task_type'] for task in payload['tasks']]
        self.assertNotIn('profile', task_types)

    def test_legacy_review_task_cannot_be_completed_without_a_real_action(self):
        task = Task.objects.create(
            user=self.user,
            task_type='review',
            description='Comparte tu experiencia',
            boost_reward=8.00,
        )

        response = self.client.post(f'/api/tasks/tasks/{task.pk}/complete/')

        self.assertEqual(response.status_code, 400)
        task.refresh_from_db()
        self.user.refresh_from_db()
        self.assertEqual(task.status, 'pending')
        self.assertEqual(float(self.user.boost_balance), 0.00)

    def test_profile_task_is_completed_and_rewards_boost_when_profile_is_updated(self):
        task = Task.objects.create(
            user=self.user,
            task_type='profile',
            boost_reward=3.00,
            description='Completa tu perfil para activar tu cuenta en RiseMe.',
            status='pending',
            expires_at=timezone.now() + timezone.timedelta(hours=24)
        )

        response = self.client.patch('/api/users/profile/', {
            'username': 'freeflowuser',
            'email': 'freeflow@example.com',
            'bio': 'Perfil actualizado'
        }, format='json')

        self.assertEqual(response.status_code, 200)
        task.refresh_from_db()
        self.user.refresh_from_db()
        self.assertEqual(task.status, 'completed')
        self.assertEqual(float(self.user.boost_balance), 3.00)
        self.assertEqual(float(self.user.earned_boost), 3.00)

    def test_legacy_pixabay_image_task_cannot_be_completed(self):
        task = Task.objects.create(
            user=self.user,
            task_type='like',
            boost_reward=2.00,
            description='Dale me encanta a esta imagen.',
            content_type='image',
            content_url='https://pixabay.com/get/sample_640.jpg',
            content_data={
                'platform': 'Pixabay',
                'media_type': 'image',
                'image_id': 'image-1',
            },
            action_type='like',
        )

        response = self.client.post(f'/api/tasks/tasks/{task.id}/complete/')

        self.assertEqual(response.status_code, 400)
        task.refresh_from_db()
        self.user.refresh_from_db()
        self.assertEqual(task.status, 'pending')
        self.assertEqual(float(self.user.boost_balance), 0.00)
        self.assertEqual(float(self.user.earned_boost), 0.00)

    def test_video_completion_does_not_exceed_the_daily_task_quota(self):
        task = Task.objects.create(
            user=self.user,
            task_type='video',
            boost_reward=5.00,
            description='Ver un video breve.',
            status='pending',
            content_data={'duration': 20, 'original_duration': 45, 'video_id': 'abc123'},
            expires_at=timezone.now() + timezone.timedelta(hours=24)
        )

        too_short_response = self.client.post(
            f'/api/tasks/tasks/{task.id}/complete/',
            {'watched_seconds': 8},
            format='json'
        )
        self.assertEqual(too_short_response.status_code, 400)
        self.assertIn('9 segundos', too_short_response.json()['error'])
        task.refresh_from_db()
        self.assertEqual(task.status, 'pending')

        response = self.client.post(
            f'/api/tasks/tasks/{task.id}/complete/',
            {'watched_seconds': 9},
            format='json'
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            Task.objects.filter(user=self.user, task_type='video', status='pending').count(),
            0
        )
        self.assertEqual(Task.objects.filter(user=self.user).count(), 1)

    def test_survey_responses_store_user_preferences_for_future_tasks(self):
        task = Task.objects.create(
            user=self.user,
            task_type='survey',
            boost_reward=6.00,
            description='Completa una encuesta breve para mejorar RiseMe.',
            status='pending',
            content_data={
                'survey_title': 'Preferencias de usuario',
                'questions': [
                    {'id': 'q1', 'question': '¿Qué te interesa más?', 'type': 'single_choice', 'options': ['Videos', 'Recompensas', 'Referidos']}
                ]
            },
            expires_at=timezone.now() + timezone.timedelta(hours=24)
        )

        response = self.client.post(
            f'/api/tasks/tasks/{task.id}/complete/',
            {'survey_responses': {'q1': 'Videos'}},
            format='json'
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertIn('preferred_task_types', self.user.task_preferences)
        self.assertIn('video', self.user.task_preferences['preferred_task_types'])

    def test_platform_surveys_are_limited_to_ten_unique_templates(self):
        viewset = TaskViewSet()
        seen_titles = []
        for _ in range(12):
            survey = viewset.get_platform_survey_task(self.user)
            if survey:
                title = survey['content_data']['survey_title']
                seen_titles.append(title)
                Task.objects.create(
                    user=self.user,
                    task_type='survey',
                    boost_reward=6.00,
                    description='Encuesta de prueba',
                    content_type='survey',
                    content_data={'survey_title': title},
                    status='completed',
                    expires_at=timezone.now() + timezone.timedelta(hours=24)
                )

        self.assertEqual(len(set(seen_titles)), 10)

    def test_survey_completion_does_not_create_tasks_outside_the_daily_quota(self):
        for title in ['Encuesta interna de RiseMe', 'Encuesta de satisfacción RiseMe', 'Encuesta de feedback RiseMe']:
            Task.objects.create(
                user=self.user,
                task_type='survey',
                boost_reward=6.00,
                description='Encuesta completa',
                status='completed',
                content_data={'survey_title': title},
                expires_at=timezone.now() + timezone.timedelta(hours=24)
            )

        task = Task.objects.create(
            user=self.user,
            task_type='survey',
            boost_reward=6.00,
            description='Encuesta de prueba',
            status='pending',
            content_data={'survey_title': 'Preferencias de usuario'},
            expires_at=timezone.now() + timezone.timedelta(hours=24)
        )

        response = self.client.post(
            f'/api/tasks/tasks/{task.id}/complete/',
            {'survey_responses': {'q1': 'Videos'}},
            format='json'
        )

        self.assertEqual(response.status_code, 200)
        pending_surveys = Task.objects.filter(user=self.user, task_type='survey', status='pending')
        self.assertEqual(pending_surveys.count(), 0)
        self.assertEqual(Task.objects.filter(user=self.user).count(), 4)


class TaskExternalOffersTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='provideruser',
            email='provider@example.com',
            password='testpass123'
        )
        UserPlan.objects.get_or_create(
            user=self.user,
            defaults={
                'plan_name': 'Starter',
                'is_active': True,
                'daily_tasks': 15,
                'bonus_percentage': 10,
                'weekly_withdrawal_limit': 10
            }
        )
        self.client.force_authenticate(self.user)

    def test_external_offers_endpoint_returns_no_fake_provider_tasks(self):
        response = self.client.get('/api/tasks/tasks/adgate_tasks/')

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn('offers', payload)
        self.assertEqual(payload['tasks'], [])
        self.assertEqual(payload['offers'], [])
        self.assertEqual(payload['plan_info']['task_types'], ['video', 'survey'])
