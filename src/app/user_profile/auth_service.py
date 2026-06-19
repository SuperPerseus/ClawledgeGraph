"""用户认证服务：注册、登录、密码管理"""

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

import bcrypt
import jwt

from .models import User
from .user_repo import UserRepo

logger = logging.getLogger(__name__)


class AuthService:
    """用户认证服务"""

    def __init__(
        self,
        user_repo: UserRepo,
        pepper: Optional[str] = None,
        jwt_secret: Optional[str] = None,
        jwt_expire_hours: int = 24
    ):
        self._user_repo = user_repo
        self._pepper = pepper or os.getenv("PASSWORD_PEPPER", "")
        self._jwt_secret = jwt_secret or os.getenv("JWT_SECRET_KEY")
        if not self._jwt_secret:
            raise RuntimeError(
                "未配置 JWT_SECRET_KEY 环境变量。"
                "JWT 签名密钥为必填项，请在 .env 文件中设置此值后重新启动服务。"
            )
        self._jwt_expire_hours = jwt_expire_hours

    def _hash_password(self, plain_password: str) -> str:
        """哈希密码：bcrypt + pepper（自动加盐，rounds=12）"""
        peppered = f"{plain_password}{self._pepper}"
        hashed = bcrypt.hashpw(peppered.encode(), bcrypt.gensalt(rounds=12))
        return hashed.decode()

    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        """验证密码"""
        try:
            peppered = f"{plain_password}{self._pepper}"
            return bcrypt.checkpw(peppered.encode(), hashed_password.encode())
        except Exception:
            return False

    def _generate_neo4j_label(self, user_id: UUID) -> str:
        """生成用户的 Neo4j 标签（取 user_id 前 8 位保证唯一且简短）"""
        return f"User_{str(user_id)[:8]}"

    async def register(self, username: str, password: str) -> Optional[User]:
        """
        用户注册：由 DB 分配真实 user_id，在同一事务内生成并写入 neo4j_label。
        :return: 成功返回User对象，失败返回None
        """
        if await self._user_repo.username_exists(username):
            logger.warning("用户名已存在: %s", username)
            return None

        password_hash = self._hash_password(password)

        try:
            # label_factory 在事务内被调用，确保标签基于真实数据库 user_id 生成
            user_id = await self._user_repo.create_user(
                username=username,
                password_hash=password_hash,
                label_factory=self._generate_neo4j_label,
            )

            # 查询并返回完整用户对象
            record = await self._user_repo.get_by_id(user_id)
            if record:
                return User(
                    id=record["id"],
                    username=record["username"],
                    password_hash=record["password_hash"],
                    neo4j_label=record["neo4j_label"],
                    created_at=record["created_at"],
                    is_active=record["is_active"]
                )
            # create_user 成功但 get_by_id 返回空，属于数据一致性异常
            logger.error("用户注册后无法查询到记录，user_id=%s", user_id)
            return None
        except Exception as e:
            logger.error("用户注册失败: %s", e, exc_info=True)
            return None

    async def login(self, username: str, password: str) -> Optional[User]:
        """
        用户登录验证
        :return: 成功返回User对象，失败返回None
        """
        record = await self._user_repo.get_by_username(username)
        if not record:
            logger.warning("用户不存在: %s", username)
            return None

        # 验证密码
        if not self.verify_password(password, record["password_hash"]):
            logger.warning("密码验证失败: %s", username)
            return None

        logger.info("用户登录成功: %s", username)
        return User(
            id=record["id"],
            username=record["username"],
            password_hash=record["password_hash"],
            neo4j_label=record["neo4j_label"],
            created_at=record["created_at"],
            is_active=record["is_active"]
        )

    def generate_token(self, user_id: UUID) -> str:
        """生成JWT token"""
        now = datetime.now(timezone.utc)
        payload = {
            "user_id": str(user_id),
            "exp": now + timedelta(hours=self._jwt_expire_hours),
            "iat": now
        }
        return jwt.encode(payload, self._jwt_secret, algorithm="HS256")

    def verify_token(self, token: str) -> Optional[UUID]:
        """验证JWT token，返回user_id"""
        try:
            payload = jwt.decode(token, self._jwt_secret, algorithms=["HS256"])
            return UUID(payload["user_id"])
        except jwt.ExpiredSignatureError:
            logger.warning("Token已过期")
            return None
        except jwt.InvalidTokenError as e:
            logger.warning("Token验证失败: %s", e)
            return None
