"""Leitura do relatório "falta cursar" (.xlsx) exportado do SAU."""

import io
import zipfile

from gradeflow.application.ports import SpreadsheetReader
from gradeflow.domain.shared import ValidationError

XLSX_SIGNATURE = b"PK\x03\x04"


class OpenpyxlSpreadsheetReader(SpreadsheetReader):
    """Lê apenas os valores das células (RNF-11): fórmulas e macros não
    são executadas, e o arquivo é tratado só como dado."""

    def cell_values(self, content: bytes) -> list[str]:
        if not content.startswith(XLSX_SIGNATURE):
            raise ValidationError("O arquivo não é uma planilha .xlsx "
                                  "válida.")
        from openpyxl import load_workbook
        try:
            workbook = load_workbook(io.BytesIO(content), read_only=True,
                                     data_only=True)
        except (zipfile.BadZipFile, KeyError, ValueError, OSError):
            raise ValidationError("Não foi possível ler a planilha. Envie "
                                  "o arquivo .xlsx gerado pelo SAU.")
        values = []
        try:
            for sheet in workbook.worksheets:
                for row in sheet.iter_rows(values_only=True):
                    values.extend(str(v).strip() for v in row
                                  if v is not None)
        finally:
            workbook.close()
        return values
