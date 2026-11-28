"""Alerts, news / fundamentals, and FYI notifications."""
from __future__ import annotations

from ..validation import require_id
from .base import Service


class Alerts(Service):
    def available_alerts(self, account_id: str) -> list:
        return self.http.get(f"/iserver/account/{require_id(account_id, 'account_id')}/alerts")

    def mta_alerts(self) -> list:
        return self.http.get("/iserver/account/mta")

    def alert_details(self, alert_id: str) -> dict:
        return self.http.get(f"/iserver/account/alert/{require_id(alert_id, 'alert_id')}")

    def create_or_modify_alert(self, account_id: str, alert: dict) -> dict:
        account = require_id(account_id, "account_id")
        return self.http.post(f"/iserver/account/{account}/alert", alert)

    def activate_alert(self, account_id: str, alert_id: str, activate: bool = True) -> dict:
        account, alert = require_id(account_id, "account_id"), require_id(alert_id, "alert_id")
        return self.http.post(
            f"/iserver/account/{account}/alert/activate", {"alertId": int(alert), "alertActive": int(activate)}
        )

    def delete_alert(self, account_id: str, alert_id: str) -> dict:
        account, alert = require_id(account_id, "account_id"), require_id(alert_id, "alert_id")
        return self.http.delete(f"/iserver/account/{account}/alert/{alert}")


class Data(Service):
    def portfolio_news(self) -> dict:
        return self.http.get("/iserver/news/portfolio")

    def top_news(self) -> dict:
        return self.http.get("/iserver/news/top")

    def news_sources(self) -> dict:
        return self.http.get("/iserver/news/sources")

    def news_briefings(self) -> dict:
        return self.http.get("/iserver/news/briefing")

    def summary(self, contract_id: str) -> dict:
        """Fundamentals summary."""
        return self.http.get(f"/iserver/fundamentals/{require_id(contract_id, 'contract_id')}/summary")


class FYI(Service):
    def unread_number(self) -> dict:
        return self.http.get("/fyi/unreadnumber")

    def settings(self) -> list:
        return self.http.get("/fyi/settings")

    def toggle_setting(self, typecode: str, enabled: bool = True) -> dict:
        return self.http.post(f"/fyi/settings/{require_id(typecode, 'typecode')}", {"enabled": enabled})

    def disclaimer(self, typecode: str) -> dict:
        return self.http.get(f"/fyi/disclaimer/{require_id(typecode, 'typecode')}")

    def accept_disclaimer(self, typecode: str) -> dict:
        return self.http.put(f"/fyi/disclaimer/{require_id(typecode, 'typecode')}")

    def delivery_options(self) -> dict:
        return self.http.get("/fyi/deliveryoptions")

    def toggle_email_delivery(self, enabled: bool = True) -> dict:
        return self.http.put("/fyi/deliveryoptions/email", {"enabled": enabled})

    def toggle_device_delivery(self, device_id: str, enabled: bool = True) -> dict:
        device = require_id(device_id, "device_id")
        return self.http.post("/fyi/deliveryoptions/device", {"deviceId": device, "enabled": enabled})

    def delete_device(self, device_id: str) -> dict:
        return self.http.delete(f"/fyi/deliveryoptions/{require_id(device_id, 'device_id')}")

    def notifications(self, max_count: str | None = None, include_read: bool | None = None) -> list:
        return self.http.get(
            "/fyi/notifications", max=max_count, include="read" if include_read else None
        )

    def more_notifications(self, notification_id: str) -> list:
        return self.http.get("/fyi/notifications/more", id=require_id(notification_id, "notification_id"))

    def mark_notification_read(self, notification_id: str) -> dict:
        return self.http.put(f"/fyi/notifications/{require_id(notification_id, 'notification_id')}")
