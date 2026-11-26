from pydantic import BaseModel, Field


class RefinedLine(BaseModel):
    start: float
    end: float
    speaker: str = Field(
        description=(
            'Çağrı rolü: tam olarak "Temsilci" veya "Müşteri 1", "Müşteri 2" gibi. '
            "SPEAKER_00/01 yazma."
        )
    )
    text: str
    groq_ids: list[int] = Field(
        description="Bu satırın kaynak Groq segment id listesi. Bölünen segmentte aynı id tekrarlanır."
    )


class RefinedTranscript(BaseModel):
    lines: list[RefinedLine]