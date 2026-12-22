-- CreateTable
CREATE TABLE "sync_accounts" (
    "user_id" TEXT NOT NULL,
    "state" JSONB NOT NULL,
    "version" INTEGER NOT NULL DEFAULT 1,
    "updated_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "sync_accounts_pkey" PRIMARY KEY ("user_id")
);
