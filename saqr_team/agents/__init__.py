from .analytics import AnalyticsAgent
from .base import Agent
from .creative import CreativeStudio
from .editorial import EditorialAgent
from .executive import ExecutiveDirector
from .facebook import FacebookAgent
from .instagram import InstagramAgent
from .trend import TrendAgent
from .video import VideoAgent

ALL_AGENTS = {
    "executive": ExecutiveDirector,
    "trend": TrendAgent,
    "editorial": EditorialAgent,
    "facebook": FacebookAgent,
    "instagram": InstagramAgent,
    "creative": CreativeStudio,
    "video": VideoAgent,
    "analytics": AnalyticsAgent,
}

__all__ = ["ALL_AGENTS", "Agent", "AnalyticsAgent", "CreativeStudio", "EditorialAgent",
           "ExecutiveDirector", "FacebookAgent", "InstagramAgent", "TrendAgent", "VideoAgent"]
