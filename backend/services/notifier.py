import os
import requests
from dotenv import load_dotenv
from typing import Any

load_dotenv()

def send_discord_alert(title: str, description: str, color: int = 0x3498db, fields: list = None):
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL")
    if not webhook_url:
        print("Warning: DISCORD_WEBHOOK_URL is not set.")
        return

    embed = {
        "title": title,
        "description": description,
        "color": color
    }
    
    if fields:
        embed["fields"] = fields

    payload = {
        "embeds": [embed]
    }

    try:
        response = requests.post(webhook_url, json=payload, timeout=10)
        response.raise_for_status()
    except Exception as e:
        print(f"Failed to send discord alert: {e}")


def build_trade_alert(
    *,
    side: str,
    ticker: str,
    company_name: str | None,
    price: float,
    quantity: int,
    strategy: str,
    reason: str,
    target_price: float | None = None,
    stop_price: float | None = None,
    profit_loss: float | None = None,
    profit_rate: float | None = None,
    remaining_quantity: int | None = None,
) -> dict[str, Any]:
    """Return a consistently formatted BUY/SELL Discord embed."""
    normalized_side = side.upper()
    if normalized_side not in {"BUY", "SELL"}:
        raise ValueError("Trade alert side must be BUY or SELL")

    company = (company_name or ticker).strip()
    display_reason = (reason or "조건 정보 없음")[:1024]
    total = price * quantity
    is_buy = normalized_side == "BUY"
    fields = [
        {"name": "회사", "value": f"{company} ({ticker})", "inline": True},
        {"name": "수량", "value": f"{quantity:,}주", "inline": True},
        {"name": "매수가" if is_buy else "매도가", "value": f"${price:,.2f}", "inline": True},
        {"name": "총 매수금액" if is_buy else "총 매도금액", "value": f"${total:,.2f}", "inline": True},
        {"name": "전략", "value": strategy or "미분류", "inline": True},
        {"name": "매수 조건" if is_buy else "매도 사유", "value": display_reason, "inline": False},
    ]
    if is_buy:
        fields.extend(
            [
                {"name": "목표가", "value": f"${target_price:,.2f}" if target_price else "미설정", "inline": True},
                {"name": "손절가", "value": f"${stop_price:,.2f}" if stop_price else "미설정", "inline": True},
            ]
        )
    else:
        if profit_loss is not None and profit_rate is not None:
            fields.append(
                {
                    "name": "실현 손익",
                    "value": f"${profit_loss:+,.2f} ({profit_rate:+.2f}%)",
                    "inline": True,
                }
            )
        if remaining_quantity is not None:
            fields.append({"name": "잔여 수량", "value": f"{remaining_quantity:,}주", "inline": True})

    return {
        "title": f"{'🛒 매수' if is_buy else '💸 매도'} 체결 · {ticker}",
        "description": "가상 포트폴리오 거래가 체결되었습니다.",
        "color": 0x3498DB if is_buy else 0x2ECC71 if (profit_loss or 0) >= 0 else 0xE74C3C,
        "fields": fields,
    }


def send_trade_alert(**trade: Any) -> None:
    """Send only a completed virtual BUY or SELL transaction to Discord."""
    embed = build_trade_alert(**trade)
    send_discord_alert(**embed)
