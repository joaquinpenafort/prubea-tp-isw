# tests/test_ticket_purchase.py
import datetime as dt
from unittest.mock import Mock
import pytest

# API mínima esperada (provocará RED al inicio si aún no existe)
from tickets.ticket_service import (
    TicketService,
    PurchaseResult,
    PurchaseError,
    PaymentMethod,  # enum: CARD, CASH
    PassType,       # enum: VIP, REGULAR
)

# ---------- Fixtures de colaboradores (mocks/stubs) ----------
@pytest.fixture
def payment_gateway():
    return Mock()

@pytest.fixture
def email_service():
    svc = Mock()
    svc.send_confirmation = Mock()
    return svc

@pytest.fixture
def calendar_open():
    cal = Mock()
    cal.is_open.return_value = True
    return cal

@pytest.fixture
def calendar_closed():
    cal = Mock()
    cal.is_open.return_value = False
    return cal

@pytest.fixture
def user_repo_registered():
    repo = Mock()
    repo.is_registered.return_value = True
    return repo

@pytest.fixture
def user_repo_unregistered():
    repo = Mock()
    repo.is_registered.return_value = False
    return repo

@pytest.fixture
def service(payment_gateway, email_service, calendar_open, user_repo_registered):
    return TicketService(
        payment_gateway=payment_gateway,
        email_service=email_service,
        calendar=calendar_open,
        user_repo=user_repo_registered,
        max_qty=10,
        today_provider=lambda: dt.date(2025, 10, 14)  # clock control → determinismo
    )

# ---------- Helpers ----------
VALID_AGES = [25, 30]  # dos visitantes adultos

# ---------- Tests de reglas básicas ----------
def test_requires_registered_user(payment_gateway, email_service, calendar_open, user_repo_unregistered):
    # Arrange
    service = TicketService(payment_gateway, email_service, calendar_open, user_repo_unregistered, max_qty=10,
                            today_provider=lambda: dt.date(2025, 10, 14))
    # Act / Assert
    with pytest.raises(PurchaseError) as e:
        service.purchase(
            user_id="u1",
            visit_date=dt.date(2025, 10, 20),
            qty=1,
            ages=[25],
            pass_type=PassType.REGULAR,
            payment_method=PaymentMethod.CARD,
        )
    assert "auth" in str(e.value).lower()

@pytest.mark.parametrize(
    "visit_date,is_open,expected_error",
    [
        (dt.date(2025, 10, 13), True, "past_date"),   # ayer (pasado)
        (dt.date(2025, 10, 20), False, "closed_date") # futuro pero día cerrado
    ],
)
def test_rejects_past_or_closed_date(payment_gateway, email_service, user_repo_registered,
                                     visit_date, is_open, expected_error):
    # Arrange
    calendar = Mock()
    calendar.is_open.return_value = is_open
    service = TicketService(payment_gateway, email_service, calendar, user_repo_registered, max_qty=10,
                            today_provider=lambda: dt.date(2025, 10, 14))
    # Act / Assert
    with pytest.raises(PurchaseError) as e:
        service.purchase(
            user_id="u1",
            visit_date=visit_date,
            qty=1,
            ages=[25],
            pass_type=PassType.REGULAR,
            payment_method=PaymentMethod.CARD,
        )
    assert expected_error in str(e.value)

@pytest.mark.parametrize(
    "qty,ages,expected_error",
    [
        (11, [25]*11, "qty_limit_exceeded"),
        (2, [25], "ages_required"),
        (0, [], "qty_min"),
    ],
)
def test_rejects_qty_over_limit_or_missing_ages(service, qty, ages, expected_error):
    # Arrange / Act / Assert
    with pytest.raises(PurchaseError) as e:
        service.purchase(
            user_id="u1",
            visit_date=dt.date(2025, 10, 20),
            qty=qty,
            ages=ages,
            pass_type=PassType.REGULAR,
            payment_method=PaymentMethod.CARD,
        )
    assert expected_error in str(e.value)

def test_requires_valid_pass_type(service):
    with pytest.raises(PurchaseError) as e:
        service.purchase(
            user_id="u1",
            visit_date=dt.date(2025, 10, 20),
            qty=1,
            ages=[25],
            pass_type="PREMIUM",  # inválido
            payment_method=PaymentMethod.CARD,
        )
    assert "invalid_pass_type" in str(e.value)

def test_requires_payment_method(service):
    with pytest.raises(PurchaseError) as e:
        service.purchase(
            user_id="u1",
            visit_date=dt.date(2025, 10, 20),
            qty=1,
            ages=[25],
            pass_type=PassType.REGULAR,
            payment_method=None,  # faltante
        )
    assert "payment_required" in str(e.value)

# ---------- Flujos de pago ----------
@pytest.mark.parametrize("pass_type", [PassType.VIP, PassType.REGULAR])
def test_card_payment_redirects_and_sends_email(service, payment_gateway, email_service, pass_type):
    # Arrange
    payment_gateway.create_checkout.return_value = "https://mercadopago/checkout/abc123"
    # Act
    result: PurchaseResult = service.purchase(
        user_id="u1",
        visit_date=dt.date(2025, 10, 20),
        qty=2,
        ages=VALID_AGES,
        pass_type=pass_type,
        payment_method=PaymentMethod.CARD,
    )
    # Assert
    payment_gateway.create_checkout.assert_called_once()
    email_service.send_confirmation.assert_called_once()
    assert result.redirect_url.startswith("http")
    assert result.qty == 2 and result.visit_date == dt.date(2025, 10, 20)

def test_cash_payment_no_redirect_sends_email(service, email_service):
    # Act
    result: PurchaseResult = service.purchase(
        user_id="u1",
        visit_date=dt.date(2025, 10, 14),  # hoy
        qty=1,
        ages=[25],
        pass_type=PassType.REGULAR,
        payment_method=PaymentMethod.CASH,
    )
    # Assert
    email_service.send_confirmation.assert_called_once()
    assert result.redirect_url is None  # no pasarela
    assert "boletería" in result.message.lower()

# ---------- Resumen final ----------
def test_returns_summary_with_count_and_date(service):
    result: PurchaseResult = service.purchase(
        user_id="u1",
        visit_date=dt.date(2025, 10, 20),
        qty=2,
        ages=VALID_AGES,
        pass_type=PassType.VIP,
        payment_method=PaymentMethod.CARD,
    )
    assert result.qty == 2
    assert result.visit_date == dt.date(2025, 10, 20)
    assert "2" in result.message and "2025-10-20" in result.message
