import unittest

from traduce_ls_adaptiv import (
    construieste_mesaj_segmentat,
    este_eroare_cota_sau_billing,
    parseaza_raspuns_segmentat,
    segmenteaza_lot,
)


class EroareAPI(Exception):
    def __init__(self, mesaj="", cod=None):
        super().__init__(mesaj)
        self.code = cod


class TestDetectareCotaGemini(unittest.TestCase):
    def test_codurile_care_opresc_rularea(self):
        for cod in (402, 403, 429):
            with self.subTest(cod=cod):
                self.assertTrue(este_eroare_cota_sau_billing(EroareAPI(cod=cod)))

    def test_mesajele_explicite_de_cota_sau_billing_opresc_rularea(self):
        mesaje = (
            "Quota exceeded for free_tier",
            "Billing account is disabled",
            "Insufficient credit balance",
        )
        for mesaj in mesaje:
            with self.subTest(mesaj=mesaj):
                self.assertTrue(este_eroare_cota_sau_billing(EroareAPI(mesaj)))

    def test_eroare_server_obisnuita_nu_este_cota(self):
        self.assertFalse(
            este_eroare_cota_sau_billing(EroareAPI("Internal server error", cod=500))
        )


class TestTraducereFaraMarcaje(unittest.TestCase):
    def test_segmentele_se_reasambleaza_cu_fragmentele_originale(self):
        lot = [
            (
                "absum",
                1,
                3,
                "before [[KEEP_10]] middle [[KEEP_11]] after",
            )
        ]
        segmente, planuri = segmenteaza_lot(lot)

        self.assertEqual(
            construieste_mesaj_segmentat(segmente),
            "1.1|before\n1.2|middle\n1.3|after",
        )
        traduse = parseaza_raspuns_segmentat(
            "1.1|înainte\n1.2|mijloc\n1.3|după",
            lot,
            segmente,
            planuri,
        )
        self.assertEqual(
            traduse,
            [("absum", 1, 3, "înainte [[KEEP_10]] mijloc [[KEEP_11]] după")],
        )

    def test_segmentele_omise_sunt_raportate_explicit(self):
        lot = [("absum", 1, 3, "text [[KEEP_10]] continuare")]
        segmente, planuri = segmenteaza_lot(lot)

        with self.assertRaisesRegex(ValueError, "a omis fragmentele"):
            parseaza_raspuns_segmentat("1.1|text tradus", lot, segmente, planuri)

    def test_piesa_doar_cu_fragmente_excluse_nu_necesita_cerere(self):
        lot = [("lemma", 0, 1, "[[KEEP_10]] [[KEEP_11]]")]
        segmente, planuri = segmenteaza_lot(lot)

        self.assertEqual(segmente, [])
        self.assertEqual(
            parseaza_raspuns_segmentat("", lot, segmente, planuri),
            [("lemma", 0, 1, "[[KEEP_10]] [[KEEP_11]]")],
        )


if __name__ == "__main__":
    unittest.main()
