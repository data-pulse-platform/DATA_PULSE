from sqlalchemy import CheckConstraint, Column, Date, ForeignKey, Integer, Numeric, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.database import Base


class RetailOrder(Base):
    __tablename__ = "retail_order"

    batch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_batch.batch_id", ondelete="RESTRICT"),
        primary_key=True,
        nullable=False,
    )
    order_id = Column(Text, primary_key=True, nullable=False)
    customer_id = Column(Text, nullable=False)
    product_id = Column(Text, nullable=False)
    order_date = Column(Date, nullable=False)
    quantity = Column(Integer, nullable=False)
    unit_price = Column(Numeric(12, 2), nullable=False)
    total_amount = Column(Numeric(14, 2), nullable=False)
    region = Column(Text, nullable=False)
    order_status = Column(Text, nullable=False)

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_retail_order_quantity_positive"),
        CheckConstraint("unit_price >= 0", name="ck_retail_order_unit_price_nonnegative"),
        CheckConstraint(
            "total_amount = quantity * unit_price",
            name="ck_retail_order_total_matches_items",
        ),
    )

    batch = relationship("DataBatch", back_populates="retail_orders")
