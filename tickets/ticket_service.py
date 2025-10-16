import datetime as dt
from dataclasses import dataclass
from enum import Enum


class PurchaseError(Exception):
    """Errores de compra con mensajes 'code_like_this' usados por los tests."""
    pass


class PaymentMethod(Enum):
    CARD = "CARD"
    CASH = "CASH"


class PassType(Enum):
    VIP = "VIP"
    REGULAR = "REGULAR"


@dataclass(frozen=True)
class PurchaseResult:
    qty: int
    visit_date: dt.date
    pass_type: PassType
    redirect_url: str | None
    message: str


class TicketService:
    def __init__(
        self,
        payment_gateway,
        email_service,
        calendar,
        user_repo,
        max_qty: int = 10,
        today_provider=lambda: dt.date.today(),
    ):
        self.payment_gateway = payment_gateway
        self.email_service = email_service
        self.calendar = calendar
        self.user_repo = user_repo
        self.max_qty = max_qty
        self.today_provider = today_provider

    # API esperada por los tests
    def purchase(
        self,
        user_id: str,
        visit_date: dt.date,
        qty: int,
        ages: list[int],
        pass_type,
        payment_method,
    ) -> PurchaseResult:
        # --- Validaciones básicas ---
        if not self.user_repo.is_registered(user_id):
            raise PurchaseError("auth_required")

        if qty is None or qty <= 0:
            raise PurchaseError("qty_min")
        if qty > self.max_qty:
            raise PurchaseError("qty_limit_exceeded")

        if ages is None or len(ages) != qty:
            raise PurchaseError("ages_required")

        if not isinstance(pass_type, PassType):
            raise PurchaseError("invalid_pass_type")

        if payment_method is None:
            raise PurchaseError("payment_required")
        if not isinstance(payment_method, PaymentMethod):
            raise PurchaseError("invalid_payment_method")

        today = self.today_provider()
        if visit_date < today:
            raise PurchaseError("past_date")
        if not self.calendar.is_open(visit_date):
            raise PurchaseError("closed_date")

        # --- Flujo de pago y efectos externos ---
        redirect_url: str | None = None
        if payment_method is PaymentMethod.CARD:
            # Pasarela de pago (Mercado Pago). Los tests solo verifican que se llame y devuelva URL.
            redirect_url = self.payment_gateway.create_checkout(
                user_id=user_id,
                date=visit_date.isoformat(),
                qty=qty,
                pass_type=pass_type.value,
            )
            message = (
                f"Compra registrada. {qty} entrada(s) para {visit_date.isoformat()}. "
                f"Tipo de pase: {pass_type.value}. Continuá en la pasarela de pago."
            )
        else:  # CASH
            message = (
                f"Compra registrada. {qty} entrada(s) para {visit_date.isoformat()}. "
                f"Tipo de pase: {pass_type.value}. Pagá en boletería."
            )

        # Envío de confirmación por email (los tests verifican que se invoque)
        self.email_service.send_confirmation(
            user_id=user_id,
            date=visit_date.isoformat(),
            qty=qty,
            pass_type=pass_type.value,
            payment_method=payment_method.value,
            message=message,
        )

        return PurchaseResult(
            qty=qty,
            visit_date=visit_date,
            pass_type=pass_type,
            redirect_url=redirect_url,
            message=message,
        )
