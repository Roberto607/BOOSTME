import { useState, useEffect, useRef } from 'react';
import { useAuth } from '../../contexts/AuthContext';
import { useNavigate } from 'react-router-dom';
import {
  Clock,
  DollarSign,
  CheckCircle2,
  PlayCircle,
  ExternalLink,
  RefreshCw,
  Gift,
  Star,
  Zap,
  Target,
  TrendingUp,
  Award,
  Crown,
  Sparkles,
  ShieldCheck,
  Users,
  BarChart3,
  ClipboardCheck,
  Heart
} from 'lucide-react';
import { tasksService } from '../../services/tasksService';

const VIDEO_REQUIRED_SECONDS = 20;
const VIDEO_WATCH_RATIO = 0.2;
const VIDEO_WATCH_MIN_SECONDS = 5;
const VIDEO_WATCH_MAX_SECONDS = 30;

const getRequiredVideoWatchSeconds = (task) => {
  const originalDuration = task?.contentData?.original_duration;
  if (originalDuration !== undefined && originalDuration !== null) {
    const duration = Number(originalDuration);
    if (!Number.isFinite(duration) || duration <= 0) return VIDEO_REQUIRED_SECONDS;
    return Math.min(
      VIDEO_WATCH_MAX_SECONDS,
      Math.max(VIDEO_WATCH_MIN_SECONDS, Math.ceil(duration * VIDEO_WATCH_RATIO))
    );
  }

  const requiredSeconds = Number(task?.contentData?.duration);
  if (!Number.isFinite(requiredSeconds) || requiredSeconds <= 0) return VIDEO_REQUIRED_SECONDS;
  return Math.min(
    VIDEO_WATCH_MAX_SECONDS,
    Math.max(VIDEO_WATCH_MIN_SECONDS, Math.ceil(requiredSeconds))
  );
};

const taskTypeLabelMap = {
  profile: 'Completar perfil',
  referral: 'Invitar referido',
  welcome: 'Ver guía de bienvenida',
  survey: 'Completar encuesta',
  goal: 'Activar objetivo',
  dashboard: 'Explorar panel',
  social: 'Invitar a un colega',
  follow: 'Seguir cuenta',
  like: 'Me encanta',
  video: 'Video',
  review: 'Reseña'
};

const featureIconMap = {
  'Más tareas diarias': Sparkles,
  'Bonos mejorados': TrendingUp,
  'Acceso prioritario a bonos': ShieldCheck,
  'Límite de retiros semanal mayor': DollarSign,
  'Tareas especiales extra': Star,
  'Soporte preferente': Users,
  'Comisiones por referidos': Gift,
  'Guías y tutoriales premium': PlayCircle,
  'Visibilidad de rendimiento': BarChart3,
  'Desafíos exclusivos': ClipboardCheck,
};

const iconMap = {
  profile: Target,
  referral: Gift,
  welcome: PlayCircle,
  survey: TrendingUp,
  goal: Award,
  dashboard: Zap,
  social: Gift,
  follow: Gift,
  like: Heart,
  video: PlayCircle
};

const TasksList = () => {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [tasks, setTasks] = useState([]);
  const [tasksLoadError, setTasksLoadError] = useState('');
  const [loading, setLoading] = useState(true);
  const [planInfo, setPlanInfo] = useState(null);
  const [activeVideoTask, setActiveVideoTask] = useState(null);
  const [videoWatchedSeconds, setVideoWatchedSeconds] = useState(0);
  const requiresPlanSelection = Boolean(user && !user.has_financial_activation);
  const [videoRequiredSeconds, setVideoRequiredSeconds] = useState(0);
  const [videoError, setVideoError] = useState(null);
  const [isCompletingVideo, setIsCompletingVideo] = useState(false);
  const [isYouTubeVideo, setIsYouTubeVideo] = useState(false);
  const [activeSurveyTask, setActiveSurveyTask] = useState(null);
  const [surveyResponses, setSurveyResponses] = useState({});
  const [surveyError, setSurveyError] = useState(null);
  const [isSubmittingSurvey, setIsSubmittingSurvey] = useState(false);
  const [preferredTaskSummary, setPreferredTaskSummary] = useState('');
  const [surveyCooldownMessage, setSurveyCooldownMessage] = useState('');
  const [now, setNow] = useState(Date.now());
  const videoRef = useRef(null);
  const youtubeContainerRef = useRef(null);
  const youtubePlayerRef = useRef(null);
  const youtubePollRef = useRef(null);
  const watchedSecondsRef = useRef(0);
  const lastTrackedPlaybackTimeRef = useRef(0);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setNow(Date.now());
    }, 1000);

    return () => window.clearInterval(timer);
  }, []);

  const getSurveyCountdownLabel = (availableAt) => {
    if (!availableAt) return '';

    const availableDate = new Date(availableAt);
    const diffMs = availableDate.getTime() - now;
    if (diffMs <= 0) return 'Disponible ahora';

    const totalSeconds = Math.max(0, Math.floor(diffMs / 1000));
    const minutes = Math.floor(totalSeconds / 60);
    const seconds = totalSeconds % 60;

    if (minutes > 0) {
      return `Disponible en ${minutes}m ${seconds.toString().padStart(2, '0')}s`;
    }

    return `Disponible en ${seconds}s`;
  };

  const isYouTubeUrl = (url) => {
    if (!url) return false;
    return /(?:youtu\.be\/|youtube\.com\/watch\?v=|youtube\.com\/embed\/)/.test(url);
  };

  const getYouTubeVideoId = (url) => {
    if (!url) return null;
    const simpleIdMatch = url.match(/(?:youtu\.be\/|youtube\.com\/watch\?v=|youtube\.com\/embed\/)([A-Za-z0-9_-]{11})/);
    if (simpleIdMatch && simpleIdMatch[1]) {
      return simpleIdMatch[1];
    }
    const params = new URLSearchParams(url.split('?')[1] || '');
    return params.get('v');
  };

  const ensureYouTubeIframeApiLoaded = () => {
    return new Promise((resolve, reject) => {
      if (window.YT && window.YT.Player) {
        resolve();
        return;
      }

      if (window.__youtubeIframeApiLoading) {
        window.__youtubeIframeApiLoading.push(resolve);
        return;
      }

      window.__youtubeIframeApiLoading = [resolve];
      const script = document.createElement('script');
      script.src = 'https://www.youtube.com/iframe_api';
      script.async = true;
      script.onerror = () => reject(new Error('No se pudo cargar la API de YouTube'));
      document.body.appendChild(script);

      window.onYouTubeIframeAPIReady = () => {
        window.__youtubeIframeApiLoading.forEach((cb) => cb());
        window.__youtubeIframeApiLoading = null;
      };
    });
  };

  const clearYoutubePoll = () => {
    if (youtubePollRef.current) {
      clearInterval(youtubePollRef.current);
      youtubePollRef.current = null;
    }
  };

  const syncTrackedWatchedSeconds = (currentTime) => {
    const safeCurrentTime = Math.floor(Number(currentTime) || 0);
    const previousTrackedTime = lastTrackedPlaybackTimeRef.current;

    if (safeCurrentTime <= previousTrackedTime) {
      lastTrackedPlaybackTimeRef.current = safeCurrentTime;
      return;
    }

    const deltaSeconds = safeCurrentTime - previousTrackedTime;
    if (deltaSeconds > 1) {
      lastTrackedPlaybackTimeRef.current = safeCurrentTime;
      return;
    }

    watchedSecondsRef.current = Math.min(videoRequiredSeconds, watchedSecondsRef.current + 1);
    lastTrackedPlaybackTimeRef.current = safeCurrentTime;
    setVideoWatchedSeconds(watchedSecondsRef.current);
  };

  const createYouTubePlayer = (videoId) => {
    if (!youtubeContainerRef.current || !window.YT || !window.YT.Player) {
      setVideoError('No se pudo iniciar el reproductor de YouTube.');
      return;
    }

    youtubePlayerRef.current = new window.YT.Player(youtubeContainerRef.current, {
      height: '360',
      width: '100%',
      videoId,
      playerVars: {
        controls: 1,
        rel: 0,
        modestbranding: 1,
        enablejsapi: 1,
      },
      events: {
        onReady: (event) => event.target.playVideo(),
        onError: (event) => {
          setVideoError('No se pudo cargar el reproductor de YouTube. Intenta recargar la página.');
          console.error('YouTube player error:', event.data);
        },
        onStateChange: async (event) => {
          const playerState = event.data;
          if (playerState === window.YT.PlayerState.PLAYING) {
            clearYoutubePoll();
            youtubePollRef.current = setInterval(async () => {
              if (!youtubePlayerRef.current) return;
              const currentTime = youtubePlayerRef.current.getCurrentTime();
              syncTrackedWatchedSeconds(currentTime);
              if (watchedSecondsRef.current >= videoRequiredSeconds) {
                clearYoutubePoll();
                await completeVideoTask();
              }
            }, 1000);
          } else if (playerState === window.YT.PlayerState.PAUSED || playerState === window.YT.PlayerState.BUFFERING || playerState === window.YT.PlayerState.CUED) {
            clearYoutubePoll();
          } else if (playerState === window.YT.PlayerState.ENDED) {
            clearYoutubePoll();
            await completeVideoTask();
          }
        }
      }
    });
  };

  useEffect(() => {
    if (!activeVideoTask || !isYouTubeVideo) return;

    const videoId = getYouTubeVideoId(activeVideoTask.url);
    if (!videoId) {
      console.error('YouTube video id not found for url:', activeVideoTask?.url);
      setVideoError('URL de YouTube inválida.');
      return;
    }

    ensureYouTubeIframeApiLoaded()
      .then(() => createYouTubePlayer(videoId))
      .catch((error) => setVideoError(error.message));

    return () => {
      clearYoutubePoll();
      if (youtubePlayerRef.current) {
        youtubePlayerRef.current.destroy();
        youtubePlayerRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeVideoTask, isYouTubeVideo, videoRequiredSeconds]);

  const loadTasks = async () => {
    try {
      const response = await tasksService.getDailyTasks();
      const backendTasks = response?.tasks || [];
      setTasksLoadError('');

      const normalizedTasks = backendTasks.map((task, index) => {
        const rawDescription = task.description || '';
        const title = task.task_type === 'video'
          ? 'Ver video'
          : task.title || taskTypeLabelMap[task.task_type] || (task.task_type || 'Tarea');
        const Icon = iconMap[task.task_type] || Zap;
        const isScheduledSurvey = task.task_type === 'survey' && task.content_data?.available_at;
        const isAvailable = !isScheduledSurvey || new Date(task.content_data.available_at) <= new Date();
        const isPendingSurvey = task.task_type === 'survey' && !isAvailable;
        const isReferralGoal = task.task_type === 'referral' && task.content_data?.referral_goal === 'invite_10';
        const requiredReferrals = isReferralGoal
          ? Number(task.content_data?.required_referrals || 10)
          : 1;
        const currentReferrals = isReferralGoal
          ? Number(task.content_data?.current_referrals || 0)
          : 0;

        const taskUrl = task.task_type === 'profile' ? null : task.content_url || task.action_url || null;
        return {
          id: task.id || `${task.task_type || 'task'}-${index}`,
          type: 'daily',
          taskType: task.task_type || null,
          title,
          description: rawDescription,
          reward: Number(task.boost_reward || 0),
          icon: Icon,
          status: task.status === 'completed' ? 'completed' : isPendingSurvey ? 'locked' : 'available',
          progress: task.status === 'completed'
            ? requiredReferrals
            : isReferralGoal
              ? Math.min(currentReferrals, requiredReferrals)
              : 0,
          maxProgress: isReferralGoal ? requiredReferrals : 1,
          provider: task.provider || task.content_data?.platform || 'RiseMe',
          payoutType: task.payoutType || 'Rise demo',
          url: taskUrl,
          actionUrl: task.action_url || null,
          contentData: task.content_data || task.action_data || {},
          targetPath: task.task_type === 'profile' ? '/Profile' : null
        };
      });

      setTasks(normalizedTasks);

      console.log('Loaded tasks (normalized):', normalizedTasks);

      const planData = {
        name: response?.plan_info?.name || user?.plan_name || 'Free',
        dailyTasks: response?.plan_info?.daily_tasks ?? ({ Starter: 5, Pro: 8, Elite: 12, Max: 16 }[user?.plan_name] || 3),
        bonus: response?.plan_info?.bonus_percentage ?? ({ Starter: 5, Pro: 10, Elite: 20, Max: 25 }[user?.plan_name] || 0),
        features: Array.isArray(response?.plan_info?.features) ? response.plan_info.features : [],
        taskTypes: Array.isArray(response?.plan_info?.task_types) ? response.plan_info.task_types : [],
        videoTasksExpected: Number(response?.plan_info?.video_tasks_expected || 0),
        videoTasksAvailable: Number(response?.plan_info?.video_tasks_available || 0),
        pixabayImageTasksExpected: Number(response?.plan_info?.pixabay_image_tasks_expected || 0),
        pixabayImageTasksAvailable: Number(response?.plan_info?.pixabay_image_tasks_available || 0),
        pixabayApiConfigured: Boolean(response?.plan_info?.pixabay_api_configured)
      };

      const hasSurveyTask = backendTasks.some((task) => task.task_type === 'survey');
      if (!hasSurveyTask) {
        setSurveyCooldownMessage('No hay más encuestas nuevas por ahora. Vuelve en 20 minutos para ver otra.');
      } else {
        setSurveyCooldownMessage('');
      }

      const preferences = user?.task_preferences || {};
      const preferredTypes = preferences.preferred_task_types || [];
      if (preferredTypes.includes('video')) {
        setPreferredTaskSummary('Tareas recomendadas para ti: videos y contenido breve.');
      } else if (preferredTypes.includes('referral')) {
        setPreferredTaskSummary('Tareas recomendadas para ti: referidos y crecimiento de red.');
      } else if (preferredTypes.includes('goal')) {
        setPreferredTaskSummary('Tareas recomendadas para ti: metas y seguimiento de progreso.');
      } else if (preferredTypes.includes('survey')) {
        setPreferredTaskSummary('Tareas recomendadas para ti: feedback y encuestas rápidas.');
      } else {
        setPreferredTaskSummary('Tu perfil aún está en aprendizaje. Pronto te mostraremos tareas más personalizadas.');
      }

      setPlanInfo(planData);
    } catch (error) {
      console.error('Error loading tasks:', error);
      setTasks([]);
      setPlanInfo(null);
      setTasksLoadError(error.message || 'No se pudieron cargar las tareas. Intenta de nuevo más tarde.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!user || requiresPlanSelection) {
      setLoading(false);
      setTasks([]);
      setPlanInfo(null);
      return;
    }

    loadTasks();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user, requiresPlanSelection]);

  useEffect(() => {
    if (!user) return;

    const hasLockedSurvey = tasks.some((task) => task.taskType === 'survey' && task.status === 'locked');
    const hasReferralGoal = tasks.some(
      (task) => task.taskType === 'referral' && task.contentData?.referral_goal === 'invite_10'
    );
    if (!hasLockedSurvey && !hasReferralGoal) return;

    const intervalId = window.setInterval(() => {
      loadTasks();
    }, 30000);

    return () => window.clearInterval(intervalId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user, tasks]);

  const handleTaskClick = async (task) => {
    const isProfileTask = task?.taskType === 'profile' || (typeof task?.id === 'string' && task.id.startsWith('profile'));

    if (isProfileTask) {
      window.location.assign('/Profile');
      return;
    }

    if (task?.taskType === 'referral' || task?.taskType === 'social' || (task?.id && typeof task.id === 'string' && task.id.startsWith('referral'))) {
      navigate('/referidos');
      return;
    }

    if (task?.taskType === 'survey') {
      if (task?.status === 'locked') {
        return;
      }
      setActiveSurveyTask(task);
      setSurveyResponses({});
      setSurveyError(null);
      return;
    }

    // For video tasks, always open the video modal even if no URL is provided.
    // Prevent falling through to the generic completion path which would POST
    // without the required `watched_seconds` and cause a 400 from backend.
    if (task?.taskType === 'video') {
      watchedSecondsRef.current = 0;
      lastTrackedPlaybackTimeRef.current = 0;
      const defaultUrl = 'https://www.youtube.com/watch?v=dQw4w9WgXcQ';
      const useUrl = task.url || task.actionUrl || defaultUrl;
      if (!task.url && !task.actionUrl) {
        console.warn('Video task missing URL; using default fallback video', { id: task.id });
      }
      console.log('Opening video task (fallback if needed):', { id: task.id, url: useUrl });
      setActiveVideoTask({ ...task, url: useUrl });
      setIsYouTubeVideo(isYouTubeUrl(useUrl));
      setVideoWatchedSeconds(0);
      setVideoRequiredSeconds(getRequiredVideoWatchSeconds(task));
      setVideoError(null);
      return;
    }

    const isPixabayImageTask = task?.taskType === 'like' && task.contentData?.media_type === 'image';
    const taskUrl = isPixabayImageTask ? null : task?.url || task?.actionUrl || null;
    if (taskUrl) {
      if (task?.taskType === 'video') {
        const isLocalVideo = taskUrl.startsWith('/') || taskUrl.endsWith('.mp4');
        const isYouTube = isYouTubeUrl(taskUrl);
        if (isLocalVideo || isYouTube) {
          const requiredSeconds = getRequiredVideoWatchSeconds(task);
          watchedSecondsRef.current = 0;
          lastTrackedPlaybackTimeRef.current = 0;
          console.log('Opening video task:', { id: task.id, url: taskUrl, requiredSeconds });
          setActiveVideoTask({ ...task, url: taskUrl });
          setIsYouTubeVideo(isYouTube);
          setVideoWatchedSeconds(0);
          setVideoRequiredSeconds(requiredSeconds);
          setVideoError(null);
          return;
        }

        window.open(taskUrl, '_blank', 'noopener,noreferrer');
        return;
      }

      window.open(taskUrl, '_blank', 'noopener,noreferrer');
      return;
    }

    try {
      if (task?.id && typeof task.id === 'string' && task.id.startsWith('welcome')) {
        setTasks((prev) => prev.map((item) => item.id === task.id ? { ...item, status: 'completed', progress: 1 } : item));
        return;
      }

      if (task?.id && typeof task.id === 'string' && task.id.startsWith('survey')) {
        setTasks((prev) => prev.map((item) => item.id === task.id ? { ...item, status: 'completed', progress: 1 } : item));
        return;
      }

      if (task?.id && typeof task.id === 'string' && task.id.startsWith('goal')) {
        setTasks((prev) => prev.map((item) => item.id === task.id ? { ...item, status: 'completed', progress: 1 } : item));
        return;
      }

      if (task?.id && typeof task.id === 'string' && task.id.startsWith('dashboard')) {
        setTasks((prev) => prev.map((item) => item.id === task.id ? { ...item, status: 'completed', progress: 1 } : item));
        return;
      }

      const response = await tasksService.completeTask(task.id);
      if (response?.message) {
        setTasks((prev) => prev.map((item) => item.id === task.id ? { ...item, status: 'completed', progress: 1 } : item));
      }
    } catch (error) {
      console.error('Error completing task:', error);
    }
  };

  const handleVideoTimeUpdate = async () => {
    if (!videoRef.current || !activeVideoTask || isCompletingVideo) return;

    const currentTime = Math.floor(videoRef.current.currentTime);
    const isPlaying = !videoRef.current.paused && !videoRef.current.ended;
    if (!isPlaying) return;

    const previousTrackedTime = lastTrackedPlaybackTimeRef.current;
    if (currentTime <= previousTrackedTime) {
      lastTrackedPlaybackTimeRef.current = currentTime;
      return;
    }

    const deltaSeconds = currentTime - previousTrackedTime;
    if (deltaSeconds > 1) {
      lastTrackedPlaybackTimeRef.current = currentTime;
      return;
    }

    watchedSecondsRef.current = Math.min(videoRequiredSeconds, watchedSecondsRef.current + 1);
    lastTrackedPlaybackTimeRef.current = currentTime;
    setVideoWatchedSeconds(watchedSecondsRef.current);

    if (watchedSecondsRef.current >= videoRequiredSeconds) {
      await completeVideoTask();
    }
  };

  const handleVideoEnded = async () => {
    if (!activeVideoTask || isCompletingVideo) return;
    const endedTime = videoRef.current ? Math.floor(videoRef.current.currentTime) : watchedSecondsRef.current;
    if (watchedSecondsRef.current >= videoRequiredSeconds || endedTime >= videoRequiredSeconds) {
      watchedSecondsRef.current = Math.max(watchedSecondsRef.current, endedTime);
      setVideoWatchedSeconds(watchedSecondsRef.current);
      await completeVideoTask();
    }
  };

  const completeVideoTask = async () => {
    if (!activeVideoTask || isCompletingVideo) return;

    let watchedSeconds = watchedSecondsRef.current;

    if (watchedSeconds < videoRequiredSeconds) {
      setVideoWatchedSeconds(watchedSeconds);
      setVideoError(`Necesitas ver el video al menos ${videoRequiredSeconds} segundos para completar la tarea.`);
      return;
    }

    setVideoError(null);
    setIsCompletingVideo(true);
    try {
      console.log('Completing video task', { id: activeVideoTask?.id, watchedSeconds, videoRequiredSeconds });
      const response = await tasksService.completeTask(activeVideoTask.id, { watched_seconds: watchedSeconds });
      if (response?.message) {
        setTasks((prev) => prev.map((item) => item.id === activeVideoTask.id ? { ...item, status: 'completed', progress: 1 } : item));
        setActiveVideoTask(null);
      }
    } catch (error) {
      console.error('Error completing video task:', error);
      setVideoError(error.message || 'Error al completar la tarea de video.');
    } finally {
      setIsCompletingVideo(false);
    }
  };

  const handleSurveyResponseChange = (questionId, value) => {
    setSurveyResponses((prev) => ({
      ...prev,
      [questionId]: value
    }));
  };

  const submitSurveyTask = async () => {
    if (!activeSurveyTask) return;

    const questions = activeSurveyTask.contentData?.questions || [];
    const unanswered = questions.filter((question) => {
      if (question.type === 'text') {
        return !surveyResponses[question.id] || surveyResponses[question.id].trim() === '';
      }
      return !surveyResponses[question.id];
    });

    if (unanswered.length > 0) {
      setSurveyError('Por favor responde todas las preguntas antes de completar la encuesta.');
      return;
    }

    setSurveyError(null);
    setIsSubmittingSurvey(true);

    try {
      const response = await tasksService.completeTask(activeSurveyTask.id, { survey_responses: surveyResponses });
      if (response?.message) {
        setTasks((prev) => prev.map((item) => item.id === activeSurveyTask.id ? { ...item, status: 'completed', progress: 1 } : item));
        await loadTasks();
        setActiveSurveyTask(null);
        setSurveyCooldownMessage('Nueva encuesta disponible en 5 minutos.');
      }
    } catch (error) {
      console.error('Error completing survey task:', error);
      setSurveyError(error.message || 'Error al completar la encuesta.');
    } finally {
      setIsSubmittingSurvey(false);
    }
  };

  const closeVideoModal = () => {
    watchedSecondsRef.current = 0;
    lastTrackedPlaybackTimeRef.current = 0;
    setActiveVideoTask(null);
    setIsYouTubeVideo(false);
    setVideoWatchedSeconds(0);
    setVideoRequiredSeconds(0);
    setVideoError(null);
    clearYoutubePoll();
    if (youtubePlayerRef.current) {
      youtubePlayerRef.current.destroy();
      youtubePlayerRef.current = null;
    }
  };

  const getTaskStatusIcon = (status) => {
    switch (status) {
      case 'completed':
        return <CheckCircle2 className="w-5 h-5 text-green-500" />;
      case 'in-progress':
        return <RefreshCw className="w-5 h-5 text-blue-500 animate-spin" />;
      case 'locked':
        return <Clock className="w-5 h-5 text-gray-400" />;
      default:
        return <PlayCircle className="w-5 h-5 text-blue-500" />;
    }
  };

  const getTaskTypeBadgeIcon = (type) => {
    switch (type) {
      case 'profile':
        return <Target className="h-3.5 w-3.5 text-slate-600" />;
      case 'referral':
      case 'social':
        return <Gift className="h-3.5 w-3.5 text-slate-600" />;
      case 'welcome':
      case 'video':
        return <PlayCircle className="h-3.5 w-3.5 text-slate-600" />;
      case 'survey':
        return <TrendingUp className="h-3.5 w-3.5 text-slate-600" />;
      case 'goal':
      case 'review':
        return <Award className="h-3.5 w-3.5 text-slate-600" />;
      case 'dashboard':
        return <Zap className="h-3.5 w-3.5 text-slate-600" />;
      case 'follow':
        return <Users className="h-3.5 w-3.5 text-slate-600" />;
      default:
        return <Zap className="h-3.5 w-3.5 text-slate-600" />;
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-purple-600"></div>
      </div>
    );
  }

  return (
    <div className="px-4 md:px-8 py-4 md:py-8">
      {requiresPlanSelection ? (
        <div className="w-full max-w-2xl md:max-w-4xl mx-auto rounded-3xl border border-amber-400 bg-amber-50 p-8 text-center shadow-lg">
          <h2 className="text-2xl font-bold text-amber-800">Selecciona un plan para ver tus tareas</h2>
          <p className="mt-3 text-sm text-amber-700">
            Actualmente solo puedes acceder a las tareas después de activar un plan. Ve a la sección de planes y elige el que quieres usar.
          </p>
          <button
            type="button"
            onClick={() => navigate('/deposit')}
            className="mt-6 rounded-2xl bg-amber-600 px-6 py-3 text-sm font-semibold text-white transition hover:bg-amber-700"
          >
            Seleccionar plan
          </button>
        </div>
      ) : (
        <>
          {planInfo && (
            <div className="w-full max-w-2xl md:max-w-4xl mx-auto mb-6">
              <div className="rounded-3xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="flex flex-col gap-5 md:flex-row md:items-center md:justify-between">
                  <div className="flex items-start gap-4">
                    <div className="rounded-3xl bg-slate-950 p-3 text-white shadow-lg">
                      <Crown className="w-5 h-5" />
                    </div>
                    <div>
                      <h3 className="text-xl font-semibold text-slate-900">Estado del plan {planInfo.name}</h3>
                      <p className="mt-1 text-sm text-slate-600">Información cargada desde el admin: tareas, bonificaciones y características del plan.</p>
                    </div>
                  </div>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                    <div className="rounded-3xl bg-slate-950 px-4 py-4 text-white shadow-lg">
                      <p className="text-sm uppercase tracking-[0.2em] text-slate-300">Tareas diarias</p>
                      <p className="mt-2 text-2xl font-semibold">{planInfo.dailyTasks}</p>
                    </div>
                    <div className="rounded-3xl bg-slate-950 px-4 py-4 text-white shadow-lg">
                      <p className="text-sm uppercase tracking-[0.2em] text-slate-300">Bonus</p>
                      <p className="mt-2 text-2xl font-semibold">+{planInfo.bonus}%</p>
                    </div>
                    <div className="rounded-3xl bg-slate-950 px-4 py-4 text-white shadow-lg">
                      <p className="text-sm uppercase tracking-[0.2em] text-slate-300">Límite retiros</p>
                      <p className="mt-2 text-2xl font-semibold">
                        {planInfo.weekly_withdrawal_limit != null
                          ? `${planInfo.weekly_withdrawal_limit} Rise / semana`
                          : '—'}
                      </p>
                    </div>
                  </div>
                </div>
                {planInfo.taskTypes?.length > 0 && (
                  <div className="mt-6 rounded-3xl bg-slate-50 p-4">
                    <h4 className="text-lg font-semibold text-slate-900">Tareas incluidas en el plan</h4>
                    <div className="mt-4 flex flex-wrap gap-2">
                      {planInfo.taskTypes.map((taskType, index) => (
                        <span key={index} className="rounded-full bg-slate-100 px-3 py-2 text-sm font-medium text-slate-700">
                          {taskTypeLabelMap[taskType] || taskType}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
                {planInfo.features?.length > 0 && (
                  <div className="mt-6 rounded-3xl bg-slate-50 p-4">
                    <h4 className="text-lg font-semibold text-slate-900">Características del plan</h4>
                    <div className="mt-4 grid gap-3 sm:grid-cols-2">
                      {planInfo.features.map((feature, index) => {
                        const FeatureIcon = featureIconMap[feature] || CheckCircle2;
                        return (
                          <div key={index} className="flex items-start gap-3 rounded-3xl border border-slate-200 bg-white px-4 py-3 text-sm text-slate-700">
                            <FeatureIcon className="mt-1 h-4 w-4 text-slate-700" />
                            <span>{feature}</span>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}
                {planInfo.videoTasksExpected > planInfo.videoTasksAvailable && (
                  <p className="mt-6 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900" role="status">
                    Hoy se cargaron {planInfo.videoTasksAvailable} de {planInfo.videoTasksExpected} videos. Revisa que la clave YOUTUBE_API_KEY esté configurada en Render.
                  </p>
                )}
                {planInfo.pixabayImageTasksExpected > planInfo.pixabayImageTasksAvailable && (
                  <p className="mt-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900" role="status">
                    {planInfo.pixabayApiConfigured
                      ? `No hay suficientes imágenes de Pixabay cargadas hoy (${planInfo.pixabayImageTasksAvailable} de ${planInfo.pixabayImageTasksExpected}). Si el cambio acaba de desplegarse, vuelve a revisar mañana; si persiste, revisa los logs del backend en Render.`
                      : 'No aparecen imágenes porque falta configurar PIXABAY_API_KEY en las variables de entorno del backend en Render.'}
                  </p>
                )}
              </div>
            </div>
          )}

          <div className="w-full max-w-2xl md:max-w-4xl mx-auto mb-6">
            <div className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-slate-950 via-indigo-950 to-sky-950 p-5 text-white shadow-xl md:p-6">
              <div className="pointer-events-none absolute -right-10 -top-14 h-40 w-40 rounded-full bg-sky-400/10 blur-2xl" />
              <div className="relative grid gap-5 md:grid-cols-2 md:items-center">
                <div className="flex items-center gap-4">
                  <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl border border-white/15 bg-white/10 shadow-inner">
                    <Sparkles className="h-7 w-7 text-amber-300" />
                  </div>
                  <div>
                    <p className="text-xs font-bold uppercase tracking-[0.22em] text-sky-200">Reto de hoy</p>
                    <h2 className="mt-1 text-2xl font-bold md:text-3xl">Tareas Disponibles</h2>
                    <p className="mt-1 text-sm text-slate-300">Completa tus tareas diarias y avanza con cada recompensa.</p>
                  </div>
                </div>
                <div className="flex flex-col gap-3 md:items-end">
                  <div className="inline-flex items-center gap-2 self-start rounded-2xl border border-white/15 bg-white/10 px-4 py-3 text-sm font-semibold text-slate-100 md:self-end">
                    <Clock className="h-4 w-4 text-sky-200" />
                    <span>Se renuevan cada día</span>
                  </div>
                  {preferredTaskSummary && (
                    <div className="w-full rounded-2xl border border-white/20 bg-white/10 px-4 py-3 text-sm text-slate-100">
                      {preferredTaskSummary}
                    </div>
                  )}
                  {surveyCooldownMessage && (
                    <div className="w-full rounded-2xl border border-amber-400/40 bg-amber-500/10 px-4 py-3 text-sm text-amber-200">
                      {surveyCooldownMessage}
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3 md:gap-6 w-full max-w-6xl mx-auto">
            {(() => {
              const filtered = tasks.filter(task => task.type === 'daily');
              if (!filtered.length) {
                return (
                  <div className="col-span-1 md:col-span-2 lg:col-span-3 flex items-center justify-center py-24 min-h-[160px]">
                    <div className="text-center text-gray-600">
                      <h3 className="text-lg font-semibold">No hay tareas disponibles</h3>
                      <p className="text-sm mt-2" role={tasksLoadError ? 'alert' : undefined}>
                        {tasksLoadError || 'Por ahora no hay tareas configuradas en el panel. Vuelve más tarde.'}
                      </p>
                    </div>
                  </div>
                );
              }

              return filtered.map((task) => {
                const Icon = task.icon || Zap;
                const completed = task.status === 'completed';
                const locked = task.status === 'locked';
                const surveyUnlockAt = task.taskType === 'survey' ? task.contentData?.available_at : null;
                const surveyCountdown = surveyUnlockAt && locked ? getSurveyCountdownLabel(surveyUnlockAt) : '';
                return (
                  <button
                    key={task.id}
                    type="button"
                    onClick={() => handleTaskClick(task)}
                    className={`group w-full text-left rounded-3xl border transition duration-200 overflow-hidden ${locked ? 'border-gray-200 bg-slate-100 opacity-80 cursor-not-allowed' : 'border-slate-200 bg-white hover:-translate-y-1 hover:shadow-xl'} ${completed ? 'bg-emerald-50 border-emerald-200' : ''}`}
                  >
                    <div className="flex flex-col gap-4 p-5 md:p-6">
                      <div className="flex items-start gap-4">
                        <div className={`flex h-14 w-14 items-center justify-center rounded-3xl text-white shadow-lg ${completed ? 'bg-emerald-500' : 'bg-gradient-to-br from-slate-900 to-slate-700'}`}>
                          <Icon className="h-6 w-6" />
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center justify-between gap-3">
                            <h3 className="truncate text-lg font-semibold text-slate-900 md:text-xl">{task.title}</h3>
                            <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold uppercase tracking-[0.12em] text-slate-700">
                              {getTaskTypeBadgeIcon(task.taskType)}
                              {taskTypeLabelMap[task.taskType] || task.taskType || 'Tarea'}
                            </span>
                          </div>
                          {task.taskType === 'video' && (
                            <p className="mt-1 line-clamp-2 text-sm text-slate-600" title={task.contentData?.title || ''}>
                              {task.contentData?.title || task.description || 'Video de YouTube'}
                            </p>
                          )}
                          {task.taskType === 'like' && task.contentData?.media_type === 'image' && (
                            <p className="mt-1 line-clamp-2 text-sm text-slate-600">
                              {task.description || 'Dale me encanta a esta imagen.'}
                            </p>
                          )}
                          {surveyCountdown && (
                            <p className="mt-2 text-xs font-medium text-amber-600">{surveyCountdown}</p>
                          )}
                        </div>
                      </div>

                      {task.taskType === 'like' && task.contentData?.media_type === 'image' && (
                        <div className="relative overflow-hidden rounded-2xl bg-slate-100">
                          <img
                            src={task.contentData.image_url || task.url}
                            alt={task.contentData.title || 'Imagen de Pixabay'}
                            loading="lazy"
                            className="aspect-[4/3] w-full object-cover"
                          />
                          <div className="absolute inset-x-0 bottom-0 flex items-center justify-between bg-gradient-to-t from-black/75 to-transparent px-4 pb-3 pt-8 text-white">
                            <span className="text-sm font-medium">
                              {completed ? 'Ya diste me encanta' : 'Dale me encanta'}
                            </span>
                            <Heart className="h-6 w-6 fill-current" aria-hidden="true" />
                          </div>
                          <p className="absolute right-3 top-3 rounded-full bg-black/55 px-3 py-1 text-xs font-medium text-white">
                            Foto de {task.contentData.author || 'Pixabay'}
                          </p>
                        </div>
                      )}

                      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                        <div className="inline-flex items-center gap-2 rounded-full bg-slate-100 px-3 py-2 text-sm font-medium text-slate-700">
                          {getTaskStatusIcon(task.status)}
                          <span>
                            {completed ? 'Completada' : locked ? 'Bloqueada' : 'Disponible'}
                          </span>
                        </div>
                        <div className="inline-flex items-center gap-2 rounded-full bg-emerald-50 px-3 py-2 text-sm font-semibold text-emerald-700">
                          <DollarSign className="h-4 w-4" />
                          <span>+{task.reward}</span>
                        </div>
                      </div>

                      {task.provider && (
                        <div className="flex flex-wrap gap-2 text-xs text-slate-500">
                          <span className="rounded-full bg-slate-100 px-2 py-1">{task.provider}</span>
                          {task.payoutType && (
                            <span className="rounded-full bg-sky-100 px-2 py-1 text-sky-700">{task.payoutType}</span>
                          )}
                        </div>
                      )}

                      {task.maxProgress > 1 && (
                        <div className="mt-3">
                          <div className="h-2 overflow-hidden rounded-full bg-slate-200">
                            <div
                              className="h-full rounded-full bg-gradient-to-r from-slate-900 to-slate-700 transition-all duration-300"
                              style={{ width: `${(task.progress / task.maxProgress) * 100}%` }}
                            />
                          </div>
                          <p className="mt-2 text-right text-xs font-medium text-slate-500">
                            {task.taskType === 'referral'
                              ? `${task.progress}/${task.maxProgress} referidos`
                              : `${task.progress}/${task.maxProgress}`}
                          </p>
                        </div>
                      )}
                    </div>
                  </button>
                );
              });
            })()}
          </div>

          {tasks.some((task) => task.contentData?.media_type === 'image' && task.contentData?.platform === 'Pixabay') && (
            <p className="mt-4 text-center text-sm text-slate-500">
              Imágenes proporcionadas por{' '}
              <a
                href="https://pixabay.com/"
                target="_blank"
                rel="noopener noreferrer"
                className="font-semibold text-sky-700 underline"
              >
                Pixabay
              </a>
              .
            </p>
          )}

          {tasks.some((task) => task.taskType === 'video' && task.contentData?.platform === 'Pixabay') && (
            <p className="mt-4 text-center text-sm text-slate-500">
              Videos proporcionados por{' '}
              <a
                href="https://pixabay.com/videos/"
                target="_blank"
                rel="noopener noreferrer"
                className="font-semibold text-sky-700 underline"
              >
                Pixabay
              </a>
              .
            </p>
          )}

          {activeVideoTask && (
            <div className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto bg-black/60 p-2 sm:p-4">
              <div className="flex max-h-[calc(100dvh-1rem)] w-full max-w-5xl flex-col overflow-hidden rounded-3xl bg-white shadow-2xl sm:max-h-[calc(100dvh-2rem)]">
                <div className="flex shrink-0 flex-col gap-2 border-b px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-6">
                  <div>
                    <h3 className="text-xl font-semibold text-slate-900">Ver video</h3>
                    <p className="mt-1 text-sm text-slate-600">
                      {activeVideoTask.contentData?.title || activeVideoTask.description || 'Video de YouTube'}
                    </p>
                    {activeVideoTask.contentData?.platform === 'Pixabay' && (
                      <a
                        href={activeVideoTask.contentData.source_url || 'https://pixabay.com/videos/'}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-1 inline-block text-sm font-medium text-sky-700 underline"
                      >
                        Video de Pixabay · por {activeVideoTask.contentData.author || 'Pixabay'}
                      </a>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={closeVideoModal}
                    className="rounded-2xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-50"
                  >
                    Cerrar
                  </button>
                </div>
                <div className="flex min-h-0 flex-1 items-center justify-center overflow-y-auto px-3 py-3 sm:px-6 sm:py-4">
                  {isYouTubeVideo ? (
                    <div
                      className="relative aspect-video w-full"
                      style={{ maxHeight: '58dvh', maxWidth: 'min(100%, 103dvh)' }}
                    >
                      <div ref={youtubeContainerRef} className="absolute inset-0 rounded-3xl bg-slate-900 overflow-hidden" />
                    </div>
                  ) : (
                    <video
                      ref={videoRef}
                      src={activeVideoTask.url || activeVideoTask.actionUrl}
                      controls
                      onTimeUpdate={handleVideoTimeUpdate}
                      onEnded={handleVideoEnded}
                      className="w-full h-auto max-h-[60vh] rounded-3xl bg-slate-900 object-contain"
                    />
                  )}
                </div>
                <div className="shrink-0 border-t bg-white px-4 py-3 sm:px-6">
                  <div className="mb-2 flex items-center justify-between gap-3 text-sm text-slate-600">
                    <span>Tiempo mínimo de reproducción</span>
                    <span className="font-semibold text-slate-900">
                      {videoWatchedSeconds}s vistos / {videoRequiredSeconds}s requeridos
                    </span>
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-slate-200">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-slate-900 to-slate-500 transition-all duration-300"
                      style={{ width: `${Math.min((videoWatchedSeconds / (videoRequiredSeconds || 1)) * 100, 100)}%` }}
                    />
                  </div>
                  {videoError && (
                    <p className="mt-2 text-sm font-medium text-rose-600">{videoError}</p>
                  )}
                  <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:justify-end">
                    <button
                      type="button"
                      onClick={closeVideoModal}
                      className="rounded-2xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 transition hover:bg-slate-50"
                    >
                      Cancelar
                    </button>
                    <button
                      type="button"
                      onClick={completeVideoTask}
                      disabled={isCompletingVideo || videoWatchedSeconds < videoRequiredSeconds}
                      className="inline-flex items-center justify-center rounded-2xl bg-slate-950 px-5 py-2.5 text-sm font-semibold text-white transition disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {isCompletingVideo ? 'Registrando...' : videoWatchedSeconds >= videoRequiredSeconds ? 'Completar tarea' : `Ver ${videoRequiredSeconds}s`}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}

          {activeSurveyTask && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 sm:p-6">
              <div className="w-full max-w-2xl max-h-[calc(100vh-3rem)] overflow-hidden rounded-3xl bg-white shadow-2xl">
                <div className="flex flex-col gap-2 border-b px-4 py-3 sm:px-6 sm:py-4 sm:flex-row sm:items-center sm:justify-between">
                  <div>
                    <h3 className="text-xl font-semibold text-slate-900">{activeSurveyTask.title}</h3>
                    <p className="mt-1 text-sm text-slate-600">{activeSurveyTask.description}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setActiveSurveyTask(null)}
                    className="rounded-2xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-50"
                  >
                    Cerrar
                  </button>
                </div>
                <div className="max-h-[calc(100vh-14rem)] overflow-y-auto space-y-6 px-4 py-4 sm:px-6 sm:py-5">
                  <div className="rounded-3xl bg-slate-50 p-5">
                    <h4 className="text-lg font-semibold text-slate-900">{activeSurveyTask.contentData?.survey_title || 'Encuesta'}</h4>
                    <p className="mt-2 text-sm text-slate-600">Responde las preguntas y completa la tarea para ganar Rise.</p>
                  </div>
                  {activeSurveyTask.contentData?.questions?.map((question) => (
                    <div key={question.id} className="rounded-3xl border border-slate-200 bg-white p-5">
                      <p className="text-sm font-semibold text-slate-800">{question.question}</p>
                      {question.type === 'single_choice' && (
                        <div className="mt-4 grid gap-3 sm:grid-cols-2">
                          {question.options.map((option) => (
                            <label key={option} className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm cursor-pointer hover:border-slate-400">
                              <input
                                type="radio"
                                name={question.id}
                                value={option}
                                checked={surveyResponses[question.id] === option}
                                onChange={() => handleSurveyResponseChange(question.id, option)}
                                className="accent-slate-900"
                              />
                              <span>{option}</span>
                            </label>
                          ))}
                        </div>
                      )}
                      {question.type === 'text' && (
                        <textarea
                          value={surveyResponses[question.id] || ''}
                          onChange={(event) => handleSurveyResponseChange(question.id, event.target.value)}
                          rows={4}
                          className="mt-4 w-full rounded-3xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-800 outline-none transition focus:border-slate-400"
                          placeholder="Escribe tu respuesta aquí..."
                        />
                      )}
                    </div>
                  ))}
                  {surveyError && (
                    <p className="text-sm font-semibold text-rose-600">{surveyError}</p>
                  )}
                  <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
                    <button
                      type="button"
                      onClick={() => setActiveSurveyTask(null)}
                      className="rounded-2xl border border-slate-300 bg-white px-5 py-3 text-sm font-semibold text-slate-700 transition hover:bg-slate-50"
                    >
                      Cancelar
                    </button>
                    <button
                      type="button"
                      onClick={submitSurveyTask}
                      disabled={isSubmittingSurvey}
                      className="inline-flex items-center justify-center rounded-2xl bg-slate-950 px-5 py-3 text-sm font-semibold text-white transition disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {isSubmittingSurvey ? 'Enviando...' : 'Completar encuesta'}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
};

export default TasksList;
