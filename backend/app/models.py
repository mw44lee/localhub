"""DB 테이블 정의 (설계안 4장)."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def _now() -> datetime:
    return datetime.now()


class School(Base):
    __tablename__ = "schools"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    region: Mapped[str] = mapped_column(String(20), default="")          # 철원 / 화천
    aliases: Mapped[list] = mapped_column(JSON, default=list)            # 화천중고, 신철원고 …


class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    category: Mapped[str] = mapped_column(String(50), default="")        # 청과, 수산, 공산(풀무원) …
    region: Mapped[str] = mapped_column(String(20), default="전체")      # 전체 / 철원 / 화천
    contact: Mapped[str] = mapped_column(String(100), default="")
    emails: Mapped[str] = mapped_column(String(500), default="")         # 쉼표로 여러 개
    cc: Mapped[str] = mapped_column(String(500), default="")
    order_unit: Mapped[str] = mapped_column(String(10), default="weekly")  # weekly / monthly
    type: Mapped[str] = mapped_column(String(10), default="external")      # external / internal(내부 구매)
    template: Mapped[str] = mapped_column(String(20), default="standard")  # standard / courier
    note: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(default=True)


class OrderMonth(Base):
    __tablename__ = "order_months"
    id: Mapped[int] = mapped_column(primary_key=True)
    ym: Mapped[str] = mapped_column(String(7), unique=True)              # 2026-11
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SourceFile(Base):
    __tablename__ = "source_files"
    id: Mapped[int] = mapped_column(primary_key=True)
    month_id: Mapped[int] = mapped_column(ForeignKey("order_months.id", ondelete="CASCADE"))
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id"), nullable=True)
    filename: Mapped[str] = mapped_column(String(300))
    stored_path: Mapped[str] = mapped_column(String(500))
    file_hash: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(20))                        # order / hyunpum / other / unknown
    fmt: Mapped[str] = mapped_column(String(5), default="")
    order_type: Mapped[str] = mapped_column(String(100), default="")
    meal: Mapped[str] = mapped_column(String(20), default="")
    school_text: Mapped[str] = mapped_column(String(100), default="")    # 파일에 적힌 학교명 그대로
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    line_count: Mapped[int] = mapped_column(Integer, default=0)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    __table_args__ = (UniqueConstraint("month_id", "file_hash"),)

    lines: Mapped[list[OrderLine]] = relationship(back_populates="source_file", cascade="all, delete-orphan")


class OrderLine(Base):
    __tablename__ = "order_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_file_id: Mapped[int] = mapped_column(ForeignKey("source_files.id", ondelete="CASCADE"), index=True)
    month_id: Mapped[int] = mapped_column(ForeignKey("order_months.id", ondelete="CASCADE"), index=True)
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id"), nullable=True, index=True)
    row: Mapped[int] = mapped_column(Integer)
    line_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    name: Mapped[str] = mapped_column(String(300))
    spec: Mapped[str] = mapped_column(String(100), default="")
    eco_cert: Mapped[str] = mapped_column(String(100), default="")
    origin: Mapped[str] = mapped_column(String(100), default="")
    attributes: Mapped[str] = mapped_column(Text, default="")
    total_qty: Mapped[float] = mapped_column(Float, default=0)
    food_code: Mapped[str] = mapped_column(String(20), default="")
    unit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    item_key: Mapped[str] = mapped_column(String(32), index=True)
    category: Mapped[str] = mapped_column(String(20), default="")
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    map_source: Mapped[str] = mapped_column(String(20), default="")      # history / keyword / category / manual
    map_status: Mapped[str] = mapped_column(String(20), default="unmapped")  # unmapped / auto / confirmed
    suggest_supplier_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 미매핑일 때 추천 공급처
    stock_ok: Mapped[bool | None] = mapped_column(default=False)          # 재고 사용 가능 (매핑 테이블에서 가져옴)
    note: Mapped[str] = mapped_column(Text, default="")

    source_file: Mapped[SourceFile] = relationship(back_populates="lines")
    qtys: Mapped[list[OrderLineQty]] = relationship(cascade="all, delete-orphan", lazy="selectin")
    supplier: Mapped[Supplier | None] = relationship(lazy="joined")
    school: Mapped[School | None] = relationship(lazy="joined")


class OrderLineQty(Base):
    __tablename__ = "order_line_qty"
    line_id: Mapped[int] = mapped_column(ForeignKey("order_lines.id", ondelete="CASCADE"), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    qty: Mapped[float] = mapped_column(Float)


class PriceInfo(Base):
    """현품설명서·계약단가에서 읽은 식품공통코드와 단가 (학교·월·NO 기준)."""
    __tablename__ = "price_info"
    id: Mapped[int] = mapped_column(primary_key=True)
    month_id: Mapped[int] = mapped_column(ForeignKey("order_months.id", ondelete="CASCADE"), index=True)
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id"), nullable=True)
    source_file_id: Mapped[int] = mapped_column(ForeignKey("source_files.id", ondelete="CASCADE"))
    line_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    name: Mapped[str] = mapped_column(String(300))
    attributes: Mapped[str] = mapped_column(Text, default="")
    food_code: Mapped[str] = mapped_column(String(20), default="")
    unit_price: Mapped[float | None] = mapped_column(Float, nullable=True)


class ItemHistory(Base):
    """매핑 테이블: (품목, 학교, 지역) → 공급처. 공급처가 비어 있으면 '미확정'(담당자 입력 필요)."""
    __tablename__ = "item_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_key: Mapped[str] = mapped_column(String(32), index=True)
    name_key: Mapped[str] = mapped_column(String(200), index=True)
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id"), nullable=True)
    region: Mapped[str] = mapped_column(String(20), default="")
    name: Mapped[str] = mapped_column(String(300))
    attributes: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(20), default="")
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    source: Mapped[str] = mapped_column(String(30), default="")          # learned / manual / unresolved
    count: Mapped[int] = mapped_column(Integer, default=1)
    stock_ok: Mapped[bool | None] = mapped_column(default=False)          # 재고 사용 가능: 매달 공급처 대신 재고를 고를 수 있음
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)
    __table_args__ = (UniqueConstraint("item_key", "school_id", "supplier_id"),)

    school: Mapped[School | None] = relationship(lazy="joined")
    supplier: Mapped[Supplier | None] = relationship(lazy="joined")


class MappingRule(Base):
    __tablename__ = "mapping_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    priority: Mapped[int] = mapped_column(Integer, default=100)          # 작을수록 먼저
    rule_type: Mapped[str] = mapped_column(String(20))                   # keyword / category
    keyword: Mapped[str] = mapped_column(String(100), default="")        # 속성정보·품목명에 포함될 글자
    category: Mapped[str] = mapped_column(String(20), default="")
    region: Mapped[str] = mapped_column(String(20), default="")          # 비면 전체
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id"), nullable=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id", ondelete="CASCADE"))
    set_category: Mapped[str] = mapped_column(String(20), default="")    # 규칙이 맞으면 품목구분도 지정
    active: Mapped[bool] = mapped_column(default=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    supplier: Mapped[Supplier] = relationship(lazy="joined")


class WorkflowSetting(Base):
    __tablename__ = "workflow_settings"
    stage: Mapped[str] = mapped_column(String(20), primary_key=True)     # parse / mapping / send
    mode: Mapped[str] = mapped_column(String(10), default="approve")     # auto / approve


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[int] = mapped_column(primary_key=True)
    month_id: Mapped[int] = mapped_column(ForeignKey("order_months.id", ondelete="CASCADE"))
    week_no: Mapped[int] = mapped_column(Integer, default=0)             # 0 = 월 전체
    stage: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))                      # approved / revoked
    approver: Mapped[str] = mapped_column(String(50), default="담당자")
    comment: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SupplierOrder(Base):
    __tablename__ = "supplier_orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    month_id: Mapped[int] = mapped_column(ForeignKey("order_months.id", ondelete="CASCADE"))
    week_no: Mapped[int] = mapped_column(Integer, default=0)             # 0 = 월 단위
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    file_path: Mapped[str] = mapped_column(String(500))
    version: Mapped[int] = mapped_column(Integer, default=1)
    line_count: Mapped[int] = mapped_column(Integer, default=0)
    school_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="generated")  # generated / sent / failed
    generated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    supplier: Mapped[Supplier] = relationship(lazy="joined")


class EmailLog(Base):
    __tablename__ = "email_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_order_id: Mapped[int] = mapped_column(ForeignKey("supplier_orders.id", ondelete="CASCADE"))
    to_addr: Mapped[str] = mapped_column(String(500))
    cc: Mapped[str] = mapped_column(String(500), default="")
    subject: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20))                      # sent / failed
    error: Mapped[str] = mapped_column(Text, default="")
    test_mode: Mapped[bool] = mapped_column(default=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    actor: Mapped[str] = mapped_column(String(50), default="담당자")
    action: Mapped[str] = mapped_column(String(50))
    detail: Mapped[str] = mapped_column(Text, default="")
