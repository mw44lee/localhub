"""공급처 발주서 메일 발송 (Gmail SMTP + 앱 비밀번호).

테스트 모드에서는 실제 공급처가 아니라 테스트 수신 주소로만 보낸다.
"""
from __future__ import annotations

from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import settings
from ..models import EmailLog, OrderMonth, SupplierOrder


class MailNotConfigured(Exception):
    pass


def mail_status() -> dict:
    return {
        "configured": bool(settings.smtp_user and settings.smtp_password),
        "smtp_user": settings.smtp_user,
        "test_mode": settings.mail_test_mode,
        "test_recipient": settings.mail_test_recipient or settings.smtp_user,
    }


def _split(s: str) -> list[str]:
    return [x.strip() for x in (s or "").replace(";", ",").split(",") if x.strip()]


def compose(month: OrderMonth, so: SupplierOrder) -> tuple[str, str]:
    m = int(month.ym[5:])
    wk = f"{so.week_no}주차 " if so.week_no else ""
    subject = f"[{settings.company_name}] {m}월 {wk}발주서 - {so.supplier.name}"
    body = (
        f"{so.supplier.name} 담당자님 안녕하세요.\n\n"
        f"{settings.mail_from_name}입니다. {m}월 {wk}발주서를 첨부하여 보내드립니다.\n"
        f"학교(발주처)별로 구분되어 있으니 학교별 납품일과 수량을 확인 부탁드립니다.\n\n"
        f"- 학교 수: {so.school_count}곳 / 품목 행: {so.line_count}건\n\n"
        f"문의 사항은 회신 부탁드립니다.\n감사합니다.\n\n{settings.mail_from_name} 드림"
    )
    return subject, body


def send_order(db: Session, month: OrderMonth, so: SupplierOrder) -> EmailLog:
    st = mail_status()
    if not st["configured"]:
        raise MailNotConfigured("Gmail 계정(SMTP_USER)과 앱 비밀번호(SMTP_PASSWORD)를 .env 파일에 설정해 주세요")
    if so.supplier.type == "internal":
        raise ValueError(f"'{so.supplier.name}'은 내부 구매 목록이라 메일을 보내지 않습니다")
    real_to, real_cc = _split(so.supplier.emails), _split(so.supplier.cc)
    if not real_to and not settings.mail_test_mode:
        raise ValueError(f"'{so.supplier.name}' 이메일이 등록되어 있지 않습니다")
    subject, body = compose(month, so)
    if settings.mail_test_mode:
        to, cc = [st["test_recipient"]], []
        subject = f"[테스트] {subject}"
        body = f"※ 테스트 모드 발송입니다. 실제 수신자: {', '.join(real_to) or '(미등록)'}  참조: {', '.join(real_cc) or '-'}\n\n" + body
    else:
        to, cc = real_to, real_cc

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((settings.mail_from_name, settings.smtp_user))
    msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg.set_content(body)
    p = Path(so.file_path)
    msg.add_attachment(p.read_bytes(), maintype="application",
                       subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename=p.name)

    log = EmailLog(supplier_order_id=so.id, to_addr=", ".join(to), cc=", ".join(cc), subject=subject,
                   status="sent", test_mode=settings.mail_test_mode)
    try:
        import smtplib, ssl  # 체험판(브라우저)에는 없어 필요할 때만 불러온다
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as s:
            s.starttls(context=ssl.create_default_context())
            s.login(settings.smtp_user, settings.smtp_password)
            s.send_message(msg)
        so.status = "sent"
    except Exception as e:  # 실패도 이력에 남긴다
        log.status, log.error = "failed", str(e)
        so.status = "failed"
    db.add(log)
    db.commit()
    return log
