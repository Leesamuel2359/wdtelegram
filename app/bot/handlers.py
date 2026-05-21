from __future__ import annotations

import logging

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import CommandHandler, ContextTypes

from app.bot.messages import HELP_MESSAGE, START_MESSAGE, render_summary
from app.services import MarketPriceService
from app.utils.cost_prices import CostPriceBook
from app.utils.rate_limit import UserRateLimiter


logger = logging.getLogger(__name__)
rate_limiter = UserRateLimiter()


def _reference_from_args(args: list[str]) -> str | None:
    if not args:
        return None
    reference = " ".join(args).strip()
    return reference if 3 <= len(reference) <= 32 else None


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(START_MESSAGE)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(HELP_MESSAGE)


async def price(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    reference = _reference_from_args(context.args)
    if not reference:
        await update.effective_message.reply_text("Usage: /price 126610LN")
        return

    user_id = update.effective_user.id if update.effective_user else 0
    if not rate_limiter.allow(user_id):
        await update.effective_message.reply_text("Rate limit reached. Please try again in a minute.")
        return

    await update.effective_message.reply_text(f"Searching Carousell for {reference.upper()}...")

    try:
        market_service: MarketPriceService = context.bot_data["market_service"]
        result = await market_service.get_price(reference, user_id)
        cost_prices: CostPriceBook | None = context.bot_data.get("cost_prices")
        cost_price = cost_prices.get(reference) if cost_prices else None
        await update.effective_message.reply_text(
            render_summary(result.summary, cost_price),
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
    except Exception:
        logger.exception("Failed to process price request for %s", reference)
        await update.effective_message.reply_text("I could not fetch pricing data right now. Please try again later.")


async def compare(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await price(update, context)


def build_handlers(db) -> list[CommandHandler]:
    return [
        CommandHandler("start", start),
        CommandHandler("help", help_command),
        CommandHandler("price", price),
        CommandHandler("compare", compare),
    ]
