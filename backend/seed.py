"""Şirket A ve Şirket B ile test değerlendirici eşleşmelerini yazar.

Belge kimliği, Firebase Authentication UID değeridir. Tekrar çalıştırma
mevcut belgelerin üzerine aynı kimlikle yazar.
"""

from core.config import ensure_audio_dir
from core.firebase import get_firestore, get_user_by_email

COMPANIES: tuple[dict[str, str], ...] = (
    {
        "company_id": "sirket-a",
        "name": "Şirket A",
        "email": "degerlendirici@sirketa.com",
    },
    {
        "company_id": "sirket-b",
        "name": "Şirket B",
        "email": "degerlendirici@sirketb.com",
    },
)


def seed() -> None:
    ensure_audio_dir()
    database = get_firestore()
    for company in COMPANIES:
        user = get_user_by_email(company["email"])
        database.collection("companies").document(company["company_id"]).set(
            {"name": company["name"]},
            merge=True,
        )
        (
            database.collection("companies")
            .document(company["company_id"])
            .collection("reviewers")
            .document(user.uid)
            .set(
                {
                    "uid": user.uid,
                    "email": user.email,
                    "companyId": company["company_id"],
                },
                merge=True,
            )
        )
        print(f"{company['company_id']} {user.uid}")


if __name__ == "__main__":
    seed()
