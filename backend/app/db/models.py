import uuid
from datetime import date, datetime
from decimal import Decimal

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    DDL, BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer,
    Numeric, String, Text, event, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

EMBED_DIM = 384
Money = Numeric(18, 4)


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSONB, list: JSONB}


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    filename: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    storage_key: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(20))  # pdf | image | sheet
    role: Mapped[str | None] = mapped_column(String(20))  # sheets only: invoices | ledger
    source: Mapped[str | None] = mapped_column(String(20), default="upload")  # upload | inbox | email | demo
    sender: Mapped[str | None] = mapped_column(String(255))  # email address or inbox subfolder
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    pages_done: Mapped[int] = mapped_column(Integer, default=0)
    pages_failed: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    pages: Mapped[list["Page"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    invoices: Mapped[list["Invoice"]] = relationship(back_populates="document", cascade="all, delete-orphan")


class Page(Base):
    __tablename__ = "pages"

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    page_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str | None] = mapped_column(String(20))  # text_layer | ocr | vision | sheet
    status: Mapped[str] = mapped_column(String(20), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    reason: Mapped[str | None] = mapped_column(String(100))
    text: Mapped[str | None] = mapped_column(Text)
    layout: Mapped[str | None] = mapped_column(Text)  # line-numbered text sent to the LLM
    words: Mapped[list | None] = mapped_column(JSONB)
    lines: Mapped[dict | None] = mapped_column(JSONB)  # line_id -> bbox
    ocr_conf: Mapped[float | None] = mapped_column(Float)
    width: Mapped[float | None] = mapped_column(Float)
    height: Mapped[float | None] = mapped_column(Float)
    image_key: Mapped[str | None] = mapped_column(String(120))
    content_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    tsv: Mapped[str | None] = mapped_column(TSVECTOR)

    document: Mapped[Document] = relationship(back_populates="pages")


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    sheet_name: Mapped[str | None] = mapped_column(String(120))
    row_index: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="extracted")
    doc_type: Mapped[str] = mapped_column(String(20), default="invoice")  # invoice | credit_note | receipt
    invoice_number: Mapped[str | None] = mapped_column(String(100))
    invoice_number_norm: Mapped[str | None] = mapped_column(String(100))
    invoice_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    supplier_name: Mapped[str | None] = mapped_column(String(255))
    supplier_norm: Mapped[str | None] = mapped_column(String(255))
    customer_name: Mapped[str | None] = mapped_column(String(255))
    po_number: Mapped[str | None] = mapped_column(String(100))
    currency: Mapped[str | None] = mapped_column(String(3))
    subtotal: Mapped[Decimal | None] = mapped_column(Money)
    tax: Mapped[Decimal | None] = mapped_column(Money)
    discount: Mapped[Decimal | None] = mapped_column(Money)
    shipping: Mapped[Decimal | None] = mapped_column(Money)
    total: Mapped[Decimal | None] = mapped_column(Money)
    tax_lines: Mapped[list | None] = mapped_column(JSONB)
    overall_confidence: Mapped[float | None] = mapped_column(Float)
    run_record: Mapped[dict | None] = mapped_column(JSONB)  # provider, model, prompt and schema versions, tokens, cost, time
    boundary_confidence: Mapped[float | None] = mapped_column(Float)
    flags: Mapped[list | None] = mapped_column(JSONB)
    bank_account: Mapped[str | None] = mapped_column(String(64))
    bank_evidence: Mapped[dict | None] = mapped_column(JSONB)
    supplier_bin: Mapped[str | None] = mapped_column(String(20))  # Bangladesh VAT registration (BIN)
    bin_evidence: Mapped[dict | None] = mapped_column(JSONB)
    # a credit or debit note: the invoice it corrects, as printed, and the open invoice a credit is set against
    related_invoice_number: Mapped[str | None] = mapped_column(String(100))
    related_evidence: Mapped[dict | None] = mapped_column(JSONB)
    applied_to_invoice_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    # payment terms as printed (Net 30, 2/10 Net 30) with their line, and the due date they give when none is printed
    payment_terms: Mapped[dict | None] = mapped_column(JSONB)
    terms_due_date: Mapped[date | None] = mapped_column(Date)
    approved_by: Mapped[str | None] = mapped_column(String(100))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payment_batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    payment_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    # only search reads these two, in SQL; a list of invoices does not carry them along
    search_tsv: Mapped[str | None] = mapped_column(TSVECTOR, deferred=True)
    embedding = mapped_column(Vector(EMBED_DIM), nullable=True, deferred=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    document: Mapped[Document] = relationship(back_populates="invoices")
    fields: Mapped[list["ExtractedField"]] = relationship(cascade="all, delete-orphan")
    line_items: Mapped[list["LineItem"]] = relationship(cascade="all, delete-orphan", order_by="LineItem.idx")
    findings: Mapped[list["ValidationResult"]] = relationship(cascade="all, delete-orphan")

    __mapper_args__ = {"version_id_col": version}
    __table_args__ = (
        Index("ix_invoices_supplier_number", "supplier_norm", "invoice_number_norm"),
        Index("ix_invoices_review", "created_at", postgresql_where=text("status = 'needs_review'")),
        Index("ix_invoices_search", "search_tsv", postgresql_using="gin"),
        Index("ix_invoices_supplier_trgm", "supplier_norm", postgresql_using="gin",
              postgresql_ops={"supplier_norm": "gin_trgm_ops"}),
        Index("ix_invoices_number_trgm", "invoice_number_norm", postgresql_using="gin",
              postgresql_ops={"invoice_number_norm": "gin_trgm_ops"}),
        Index("ix_invoices_embedding", "embedding", postgresql_using="hnsw",
              postgresql_ops={"embedding": "vector_cosine_ops"}),
    )


class ExtractedField(Base):
    __tablename__ = "extracted_fields"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(40))
    value_raw: Mapped[str | None] = mapped_column(Text)
    value_norm: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    page_no: Mapped[int | None] = mapped_column(Integer)
    line_id: Mapped[str | None] = mapped_column(String(20))
    bbox: Mapped[list | None] = mapped_column(JSONB)
    evidence_quote: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(10), default="llm")  # rule | llm | vision | sheet | user
    null_reason: Mapped[str | None] = mapped_column(String(30))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)


class LineItem(Base):
    __tablename__ = "line_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[Decimal | None] = mapped_column(Money)
    unit_price: Mapped[Decimal | None] = mapped_column(Money)
    amount: Mapped[Decimal | None] = mapped_column(Money)
    tax_rate: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    confidence: Mapped[float | None] = mapped_column(Float)
    evidence: Mapped[dict | None] = mapped_column(JSONB)


class ValidationResult(Base):
    __tablename__ = "validation_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    rule_code: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(10))
    field: Mapped[str | None] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text)
    expected: Mapped[str | None] = mapped_column(Text)
    actual: Mapped[str | None] = mapped_column(Text)
    related_invoice_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ix_validation_results_related", "related_invoice_id", postgresql_where=text("related_invoice_id IS NOT NULL")),)


class Correction(Base):
    __tablename__ = "corrections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(60))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    corrected_by: Mapped[str] = mapped_column(String(100), default="reviewer")
    corrected_by_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(20), default="process")
    queue: Mapped[str] = mapped_column(String(20), default="ingest")
    status: Mapped[str] = mapped_column(String(20), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProcessingEvent(Base):
    __tablename__ = "processing_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_no: Mapped[int | None] = mapped_column(Integer)
    stage: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30))
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FailedTask(Base):
    __tablename__ = "failed_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_name: Mapped[str] = mapped_column(String(100))
    args: Mapped[list | None] = mapped_column(JSONB)
    error: Mapped[str] = mapped_column(Text)
    traceback: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    kind: Mapped[str] = mapped_column(String(20))  # ledger | duplicate_copy | po_match
    left_document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    right_document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    summary: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    items: Mapped[list["ReconciliationItem"]] = relationship(cascade="all, delete-orphan")


class ReconciliationItem(Base):
    __tablename__ = "reconciliation_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reconciliation_runs.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(30))
    field: Mapped[str | None] = mapped_column(String(40))
    left_value: Mapped[str | None] = mapped_column(Text)
    right_value: Mapped[str | None] = mapped_column(Text)
    delta: Mapped[str | None] = mapped_column(String(50))
    severity: Mapped[str] = mapped_column(String(10), default="info")
    left_ref: Mapped[dict | None] = mapped_column(JSONB)
    right_ref: Mapped[dict | None] = mapped_column(JSONB)


class LlmCall(Base):
    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prompt_version: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(60))
    purpose: Mapped[str] = mapped_column(String(30))
    input_hash: Mapped[str] = mapped_column(String(64), index=True)
    response: Mapped[dict | None] = mapped_column(JSONB)  # cached structured output only
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    cached: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20), default="clerk")  # clerk | approver
    password_hash: Mapped[str] = mapped_column(String(200))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # the largest total this person may approve; empty means the role's default
    approval_limit: Mapped[Decimal | None] = mapped_column(Money)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SupplierLabel(Base):
    """A label a reviewer's correction showed us for one supplier's layout,
    e.g. this supplier prints its invoice number after "Our ref"."""
    __tablename__ = "supplier_labels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    supplier_norm: Mapped[str] = mapped_column(String(255), index=True)
    field: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(80))
    hits: Mapped[int] = mapped_column(Integer, default=1)
    learned_from: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ux_supplier_labels", "supplier_norm", "field", "label", unique=True),)


class SupplierAlias(Base):
    __tablename__ = "supplier_aliases"

    alias_norm: Mapped[str] = mapped_column(String(255), primary_key=True)
    supplier_norm: Mapped[str] = mapped_column(String(255))
    supplier_name: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PaymentBatch(Base):
    __tablename__ = "payment_batches"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    created_by: Mapped[str] = mapped_column(String(100))
    format: Mapped[str] = mapped_column(String(20))  # pain001 | csv
    invoice_count: Mapped[int] = mapped_column(Integer)
    totals: Mapped[dict] = mapped_column(JSONB)  # currency -> amount
    filename: Mapped[str] = mapped_column(String(120))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class InvoiceNote(Base):
    """A reviewer's note on an invoice. @username in the text mentions a colleague."""
    __tablename__ = "invoice_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    author: Mapped[str] = mapped_column(String(100))
    author_id: Mapped[int | None] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text)
    mentions: Mapped[list | None] = mapped_column(JSONB)  # usernames
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PaymentRun(Base):
    """Approved invoices grouped to be paid together on a planned date. A run
    is planned (draft), then its bank file is made, then it is marked paid."""
    __tablename__ = "payment_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120))
    planned_date: Mapped[date] = mapped_column(Date)
    # draft before the bank file; afterwards derived from its payment items:
    # file_made | sent | partly_confirmed | confirmed | needs_attention | cancelled
    status: Mapped[str] = mapped_column(String(20), default="draft")
    created_by: Mapped[str] = mapped_column(String(100))
    batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    paid_by: Mapped[str | None] = mapped_column(String(100))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PaymentItem(Base):
    """One invoice inside one bank file. Its status follows the bank, not a
    button: see app/pipeline/payment_state.py for the allowed moves."""
    __tablename__ = "payment_items"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payment_batches.id"), index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payment_runs.id"), index=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id"), index=True)
    # written into the bank file, sent back unchanged on the statement (ISO 20022 Max35Text)
    end_to_end_id: Mapped[str] = mapped_column(String(35), unique=True)
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3))
    creditor_name: Mapped[str | None] = mapped_column(String(140))
    creditor_account: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="file_created")
    source: Mapped[str] = mapped_column(String(30), default="bank_file")  # bank_file | legacy_manual | legacy_file
    created_by: Mapped[str | None] = mapped_column(String(100))  # who made the bank file (four-eyes)
    # Bangladesh withholding on this payment: amount = gross - vds - tds (all empty when none applies)
    gross: Mapped[Decimal | None] = mapped_column(Money)
    vds: Mapped[Decimal | None] = mapped_column(Money)
    tds: Mapped[Decimal | None] = mapped_column(Money)
    created_by_id: Mapped[int | None] = mapped_column(Integer)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        # an invoice can have only one payment that is still on its way or done
        Index("ux_payment_items_active_invoice", "invoice_id", unique=True,
              postgresql_where=text("status IN ('file_created', 'sent', 'exception', 'confirmed')")),
    )


class PaymentEvent(Base):
    """Append-only history of every payment state change. Each row carries the
    hash of the one before it, so a changed or removed row breaks the chain."""
    __tablename__ = "payment_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    payment_item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payment_items.id"), index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    event_type: Mapped[str] = mapped_column(String(40))
    from_state: Mapped[str | None] = mapped_column(String(20))
    to_state: Mapped[str] = mapped_column(String(20))
    actor_id: Mapped[int | None] = mapped_column(Integer)
    actor_name: Mapped[str] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(30))
    reason: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    prev_hash: Mapped[str] = mapped_column(String(64))
    event_hash: Mapped[str] = mapped_column(String(64), unique=True)


class ApprovalRule(Base):
    """Who must approve an invoice, by amount band, currency and supplier. See app/pipeline/approval.py."""
    __tablename__ = "approval_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    priority: Mapped[int] = mapped_column(Integer, default=100)  # lower is checked first
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    amount_from: Mapped[Decimal] = mapped_column(Money, default=0)
    amount_below: Mapped[Decimal | None] = mapped_column(Money)  # empty: no upper end
    currency: Mapped[str | None] = mapped_column(String(3))
    supplier_norm: Mapped[str | None] = mapped_column(String(255))
    step1_role: Mapped[str | None] = mapped_column(String(20))  # approver | reviewer
    step1_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    step2_role: Mapped[str | None] = mapped_column(String(20))
    step2_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_by: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Delegation(Base):
    """While someone is away, another person approves on their behalf."""
    __tablename__ = "delegations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    from_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    to_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    created_by: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class InvoiceApproval(Base):
    """One approval step given on an invoice."""
    __tablename__ = "invoice_approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    step: Mapped[int] = mapped_column(Integer)
    user_id: Mapped[int | None] = mapped_column(Integer)
    user_name: Mapped[str] = mapped_column(String(100))
    on_behalf_of: Mapped[int | None] = mapped_column(Integer)
    rule_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ux_invoice_approvals_step", "invoice_id", "step", unique=True),)


class SupplierWithholding(Base):
    """Which VDS and TDS category a supplier falls in (codes from config/withholding.yaml)."""
    __tablename__ = "supplier_withholding"

    supplier_norm: Mapped[str] = mapped_column(String(255), primary_key=True)
    vds_code: Mapped[str | None] = mapped_column(String(40))
    tds_code: Mapped[str | None] = mapped_column(String(40))
    has_psr: Mapped[bool] = mapped_column(Boolean, default=True)  # proof of return submission seen
    set_by: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class BankProfile(Base):
    """How one bank's CSV or XLSX export is laid out: which header means what."""
    __tablename__ = "bank_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    mapping: Mapped[dict] = mapped_column(JSONB)  # field -> header text
    day_first: Mapped[bool] = mapped_column(Boolean, default=True)
    currency: Mapped[str | None] = mapped_column(String(3))
    created_by: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BankStatement(Base):
    __tablename__ = "bank_statements"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    filename: Mapped[str] = mapped_column(String(255))
    format: Mapped[str] = mapped_column(String(20))  # camt053 | csv | xlsx
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    profile_id: Mapped[int | None] = mapped_column(ForeignKey("bank_profiles.id"))
    account: Mapped[str | None] = mapped_column(String(64))
    currency: Mapped[str | None] = mapped_column(String(3))
    opening_balance: Mapped[Decimal | None] = mapped_column(Money)
    closing_balance: Mapped[Decimal | None] = mapped_column(Money)
    opening_date: Mapped[date | None] = mapped_column(Date)
    closing_date: Mapped[date | None] = mapped_column(Date)
    balance_ok: Mapped[bool | None] = mapped_column(Boolean)  # empty when the statement prints no balances
    balance_difference: Mapped[Decimal | None] = mapped_column(Money)
    lines_in_file: Mapped[int] = mapped_column(Integer, default=0)
    lines_added: Mapped[int] = mapped_column(Integer, default=0)
    lines_known: Mapped[int] = mapped_column(Integer, default=0)  # already in from an earlier or overlapping statement
    uploaded_by: Mapped[str | None] = mapped_column(String(100))
    uploaded_by_id: Mapped[int | None] = mapped_column(Integer)  # four eyes: not whoever made the bank file
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BankStatementLine(Base):
    __tablename__ = "bank_statement_lines"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    statement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("bank_statements.id"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    booking_date: Mapped[date | None] = mapped_column(Date)
    value_date: Mapped[date | None] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Money)  # negative = money out
    currency: Mapped[str] = mapped_column(String(3))
    end_to_end_id: Mapped[str | None] = mapped_column(String(140), index=True)
    bank_reference: Mapped[str | None] = mapped_column(String(140))
    counterparty_name: Mapped[str | None] = mapped_column(String(140))
    counterparty_account: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(Text)
    raw: Mapped[dict | None] = mapped_column(JSONB)
    # new | confirmed | suggested | exception | unmatched | returned | failed | ignored | resolved
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)
    payment_item_ids: Mapped[list | None] = mapped_column(JSONB)
    tier: Mapped[str | None] = mapped_column(String(10))
    problem: Mapped[str | None] = mapped_column(String(40))
    reason: Mapped[str | None] = mapped_column(Text)
    evidence: Mapped[dict | None] = mapped_column(JSONB)
    decided_by: Mapped[str | None] = mapped_column(String(100))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PurchaseOrderLine(Base):
    """One ordered item: how many and at what price, for the three-way match."""
    __tablename__ = "purchase_order_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    po_key: Mapped[str] = mapped_column(String(100), index=True)  # letters and digits only, upper case
    po_number: Mapped[str] = mapped_column(String(100))
    supplier_name: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Money)
    unit_price: Mapped[Decimal | None] = mapped_column(Money)
    currency: Mapped[str | None] = mapped_column(String(3))
    source: Mapped[str] = mapped_column(String(160))  # file and row it came from, or "entered by <name>"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GoodsReceipt(Base):
    """A goods received note: what arrived at the warehouse against a purchase order."""
    __tablename__ = "goods_receipts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    grn_number: Mapped[str] = mapped_column(String(100))
    po_key: Mapped[str] = mapped_column(String(100), index=True)
    po_number: Mapped[str] = mapped_column(String(100))
    supplier_name: Mapped[str | None] = mapped_column(String(255))
    received_on: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    lines: Mapped[list["GoodsReceiptLine"]] = relationship(cascade="all, delete-orphan")

    __table_args__ = (Index("ux_goods_receipts_number", "grn_number", "po_key", unique=True),)


class GoodsReceiptLine(Base):
    __tablename__ = "goods_receipt_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    grn_id: Mapped[int] = mapped_column(ForeignKey("goods_receipts.id", ondelete="CASCADE"), index=True)
    description: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Money)


class FxRate(Base):
    """A rate an admin types in: one unit of the currency in taka on a date.
    Never fetched from outside; the newest rate on or before a day is used."""
    __tablename__ = "fx_rates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    currency: Mapped[str] = mapped_column(String(3), index=True)
    rate_to_bdt: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    rate_date: Mapped[date] = mapped_column(Date)
    source: Mapped[str | None] = mapped_column(String(200))
    set_by: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# the database itself refuses to change or delete a payment event
PAYMENT_EVENTS_APPEND_ONLY = DDL("""
CREATE OR REPLACE FUNCTION payment_events_append_only() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'payment_events is append-only: %% is not allowed', TG_OP;
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS payment_events_no_change ON payment_events;
CREATE TRIGGER payment_events_no_change BEFORE UPDATE OR DELETE ON payment_events
  FOR EACH ROW EXECUTE FUNCTION payment_events_append_only();
DROP TRIGGER IF EXISTS payment_events_no_truncate ON payment_events;
CREATE TRIGGER payment_events_no_truncate BEFORE TRUNCATE ON payment_events
  FOR EACH STATEMENT EXECUTE FUNCTION payment_events_append_only();
""")
event.listen(PaymentEvent.__table__, "after_create", PAYMENT_EVENTS_APPEND_ONLY)


Index("ix_pages_tsv", Page.tsv, postgresql_using="gin")
