import math
from datetime import date, datetime, timezone
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, computed_field, field_validator


def _iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat() + "Z" if d else None


UTC = Annotated[Optional[datetime], PlainSerializer(_iso, return_type=Optional[str])]
EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- auth / users
class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    username: str = Field(pattern=r"^[a-z0-9_]{3,20}$")
    email: str = Field(pattern=EMAIL, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: str = Field(max_length=120)
    password: str = Field(max_length=128)


class ResetIn(BaseModel):
    email: str = Field(max_length=120)
    recovery_key: str = Field(max_length=40)
    new_password: str = Field(min_length=8, max_length=128)


class PasswordResetRequestIn(BaseModel):
    email: str = Field(max_length=120)


class PasswordResetConfirmIn(BaseModel):
    token: str = Field(min_length=32, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UserOut(ORM):
    id: int
    username: str
    name: str
    status: str
    bio: str = ""
    avatar_content_type: Optional[str] = Field(default=None, exclude=True)

    @computed_field
    @property
    def avatar_url(self) -> Optional[str]:
        return f"/api/users/{self.id}/avatar" if self.avatar_content_type else None


class AuthOut(BaseModel):
    token: str
    user: UserOut
    recovery_key: Optional[str] = None


class MeOut(UserOut):
    email: str
    blocked_count: int = 0
    status_until: UTC = None
    streak_goal: int = 7
    is_admin: bool = False
    follower_count: int = 0
    following_count: int = 0


class MeUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=40)
    status: Optional[str] = Field(default=None, max_length=100)
    bio: Optional[str] = Field(default=None, max_length=280)
    status_hours: Optional[int] = Field(default=None, ge=0, le=168)  # 0 or missing = never clears
    streak_goal: Optional[int] = Field(default=None, ge=1, le=365)


class UserProfileOut(UserOut):
    follower_count: int
    following_count: int
    is_following: bool


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class RecoveryKeyRotateIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)


# ---- promises
Direction = Literal["mine", "theirs"]
Repeat = Literal["", "daily", "weekly", "monthly"]


class PromiseIn(BaseModel):
    direction: Direction
    text: str = Field(min_length=1, max_length=120)
    person: str = Field(min_length=1, max_length=40)
    note: str = Field(default="", max_length=140)
    due: Optional[date] = None
    repeat: Repeat = ""
    category: str = Field(default="", max_length=32)
    priority: Literal["low", "normal", "high"] = "normal"
    remind_at: Optional[datetime] = None
    group_id: Optional[int] = None

    @field_validator("remind_at")
    @classmethod
    def normalize_reminder(cls, value: Optional[datetime]) -> Optional[datetime]:
        return value.astimezone(timezone.utc).replace(tzinfo=None) if value and value.tzinfo else value


class PromiseUpdate(BaseModel):
    direction: Optional[Direction] = None
    text: Optional[str] = Field(default=None, min_length=1, max_length=120)
    person: Optional[str] = Field(default=None, min_length=1, max_length=40)
    note: Optional[str] = Field(default=None, max_length=140)
    due: Optional[date] = None
    repeat: Optional[Repeat] = None
    category: Optional[str] = Field(default=None, max_length=32)
    priority: Optional[Literal["low", "normal", "high"]] = None
    remind_at: Optional[datetime] = None
    group_id: Optional[int] = None

    @field_validator("remind_at")
    @classmethod
    def normalize_reminder(cls, value: Optional[datetime]) -> Optional[datetime]:
        return value.astimezone(timezone.utc).replace(tzinfo=None) if value and value.tzinfo else value


class CloseIn(BaseModel):
    status: Literal["kept", "broken"]


class PromiseOut(ORM):
    id: int
    direction: str
    text: str
    person: str
    note: str
    due: Optional[date]
    category: str
    priority: str
    remind_at: UTC
    group_id: Optional[int]
    repeat: str
    status: str
    late: bool
    closed_at: UTC
    created_at: UTC


# ---- social
class UsernameIn(BaseModel):
    username: str = Field(max_length=20)


class FriendOut(BaseModel):
    friendship_id: int
    user: UserOut


class RequestOut(BaseModel):
    id: int
    user: UserOut


class RequestsOut(BaseModel):
    incoming: list[RequestOut]
    outgoing: list[RequestOut]


class BlockIn(BaseModel):
    user_id: int


class ReportIn(BaseModel):
    kind: Literal["post", "user", "message"]
    target_id: int


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class ChatAttachmentOut(BaseModel):
    id: int
    filename: str
    content_type: str
    size: int
    created_at: UTC


class MessageOut(ORM):
    id: int
    friendship_id: int
    sender_id: int
    text: str
    kind: str = "text"
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    attachment: Optional[ChatAttachmentOut] = None
    created_at: UTC


class LocationIn(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)

    @field_validator("latitude", "longitude")
    @classmethod
    def finite_coordinates(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Coordinates must be finite numbers.")
        return value


StoryBg = Literal["", "teal", "violet", "amber", "coral", "blue", "dark"]


class PostIn(BaseModel):
    kind: Literal["post", "story"] = "post"
    bg: StoryBg = ""
    text: str = Field(min_length=1, max_length=500)


class PostOut(BaseModel):
    id: int
    kind: str
    text: str
    bg: str = ""
    created_at: UTC
    expires_at: UTC
    author: UserOut
    likes: int
    liked: bool
    mine: bool
    views: int = 0      # how many friends saw it (only filled in for your own stories)
    viewed: bool = False


class FeedOut(BaseModel):
    stories: list[PostOut]
    posts: list[PostOut]


class SharedIn(BaseModel):
    friendship_id: int
    text: str = Field(min_length=1, max_length=120)
    due: Optional[date] = None


class SharedOut(BaseModel):
    id: int
    friendship_id: int
    text: str
    due: Optional[date]
    status: str
    created_at: UTC
    closed_at: UTC
    from_user: UserOut
    to_user: UserOut


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class PushSubscriptionIn(BaseModel):
    endpoint: str = Field(pattern=r"^https://", max_length=2048)
    keys: PushKeys


class GroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class GroupInviteIn(BaseModel):
    user_id: int


class GroupOut(BaseModel):
    id: int
    name: str
    owner_id: int
    member_count: int
    created_at: UTC


class GroupMemberOut(BaseModel):
    user: UserOut
    status: str
    invited_by_id: int


class GroupDetailOut(GroupOut):
    members: list[GroupMemberOut]


class AttachmentOut(BaseModel):
    id: int
    filename: str
    content_type: str
    created_at: UTC


class AdminReportOut(BaseModel):
    id: int
    reporter_id: int
    kind: str
    target_id: int
    status: str
    created_at: UTC
