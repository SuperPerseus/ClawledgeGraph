-- 对话表：存储用户的对话会话元数据
CREATE TABLE IF NOT EXISTS conversations (
    id          UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id     UUID        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    pipeline_id TEXT        NOT NULL,
    title       TEXT        NOT NULL DEFAULT '新对话',
    created_at  BIGINT      NOT NULL  -- 毫秒时间戳，与前端保持一致
);

CREATE INDEX IF NOT EXISTS idx_conversations_user_id ON conversations(user_id);
CREATE INDEX IF NOT EXISTS idx_conversations_user_pipeline ON conversations(user_id, pipeline_id);

-- 消息表：存储对话中的每一条消息（按 position 排序还原顺序）
CREATE TABLE IF NOT EXISTS conversation_messages (
    id              UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    conversation_id UUID        NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    position        INTEGER     NOT NULL,   -- 消息在对话中的顺序（0-indexed）
    role            TEXT        NOT NULL,   -- 'user' | 'assistant'
    content         TEXT        NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_conv_messages_conv_id ON conversation_messages(conversation_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_conv_messages_conv_pos ON conversation_messages(conversation_id, position);
