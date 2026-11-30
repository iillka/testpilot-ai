from datetime import datetime
from typing import Annotated

from sqlalchemy import BigInteger, FetchedValue, text
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import mapped_column

Timestamp = DATETIME(fsp=6)

CreatedAt = Annotated[datetime, mapped_column(Timestamp, server_default=text("CURRENT_TIMESTAMP(6)"), nullable=False)]
UpdatedAt = Annotated[
    datetime,
    mapped_column(
        Timestamp,
        server_default=text("CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6)"),
        server_onupdate=FetchedValue(),
        nullable=False,
    ),
]
IdPk = Annotated[int, mapped_column(BigInteger, primary_key=True, autoincrement=True)]
