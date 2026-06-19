-- 用户表：存储用户基本信息和数据库隔离标识
CREATE TABLE IF NOT EXISTS users (
    id              UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    username        TEXT        NOT NULL UNIQUE,
    password_hash   TEXT        NOT NULL,
    neo4j_label     TEXT        NOT NULL UNIQUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_active       BOOLEAN     NOT NULL DEFAULT TRUE
);

-- 用户记忆表：存储个人化的三元组记忆
CREATE TABLE IF NOT EXISTS user_memories (
    id              UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id         UUID        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    head            TEXT        NOT NULL,
    head_type       TEXT        NOT NULL,
    relation        TEXT        NOT NULL,
    tail            TEXT        NOT NULL,
    tail_type       TEXT        NOT NULL,
    confidence      REAL        NOT NULL DEFAULT 1.0
);

CREATE INDEX IF NOT EXISTS idx_user_memories_user_id ON user_memories(user_id);

-- 记忆操作日志表：记录每次记忆整合的操作统计
CREATE TABLE IF NOT EXISTS memory_operations (
    id              UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id         UUID        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    forgotten_count INTEGER     NOT NULL DEFAULT 0,
    updated_count   INTEGER     NOT NULL DEFAULT 0,
    added_count     INTEGER     NOT NULL DEFAULT 0,
    final_count     INTEGER     NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_memory_operations_user_id ON memory_operations(user_id);
