# Painel de Atualizacao por Representante

Projeto web inspirado no `Automacao` da area de trabalho, mas focado neste fluxo:

- ler a planilha `C:\Users\Admin\Desktop\atualizado.xlsx`;
- consultar cada cliente no sistema;
- coletar a versao do campo `O2EC_id-inputEl`;
- coletar o representante do campo `O340_id-inputEl`;
- gerar um consolidado;
- gerar planilhas separadas por representante.

## Como rodar

```powershell
npm install
npm start
```

Depois abra:

```text
http://localhost:2603
```

Usei a porta `2603` para este painel poder coexistir com o projeto `Automacao` original, que costuma usar `2602`.

## Dependencias Python

O script procura o Python nesta ordem:

1. `.venv\Scripts\python.exe` dentro deste projeto
2. `C:\Users\Admin\Desktop\Automacao\.venv\Scripts\python.exe`
3. `python` do sistema

Se precisar montar um ambiente novo:

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install selenium pandas openpyxl
```

## Saidas

- `saidas\`: consolidado completo da execucao
- `representantes_separados\`: uma planilha `.xlsx` por representante

## Campos usados

- Versao: `O2EC_id-inputEl`
- Representante: `O340_id-inputEl`

Se o representante precisar vir de outro campo, basta trocar a constante `CAMPO_REPRESENTANTE` no arquivo `processar_atualizado.py`.
