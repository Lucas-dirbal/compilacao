from glob import glob
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from urllib import request as urllib_request
import json
import msvcrt
import os
import re
import sys
import time
import unicodedata
import pandas as pd
from datetime import datetime


DIRETORIO_SCRIPT = os.path.dirname(os.path.abspath(__file__))
PASTA_SAIDAS = os.path.join(DIRETORIO_SCRIPT, "saidas")
PASTA_PLANILHAS_SEPARADAS = os.path.join(DIRETORIO_SCRIPT, "representantes_separados")
CAMINHO_PLANILHA_ENTRADA = os.environ.get("AUTOMACAO_ENTRADA_XLSX", r"C:\Users\Admin\Desktop\atualizado.xlsx")
URL_SISTEMA = os.environ.get("AUTOMACAO_URL_SISTEMA", "http://192.168.1.11:8078")
SERVIDOR_AUTOMACAO_URL = os.environ.get("AUTOMACAO_SERVER_URL", "http://localhost:2603").rstrip("/")
URL_AUTOMATION_RESET = f"{SERVIDOR_AUTOMACAO_URL}/automation/reset"
URL_AUTOMATION_EVENT = f"{SERVIDOR_AUTOMACAO_URL}/automation/event"

CAMPO_CODIGO_CLIENTE = "O3F2_id-inputEl"
ABA_EMPRESA = "O20C_id_tab-btnInnerEl"
ABA_DADOS_ADICIONAIS = "O300_id_tab-btnInnerEl"
CAMPO_EMPRESA = "O2E8_id-inputEl"
CAMPO_VERSAO = "O2EC_id-inputEl"
CAMPO_REPRESENTANTE = "O340_id-inputEl"

EXECUCAO_ID = None


def garantir_pasta(caminho):
    if not os.path.exists(caminho):
        os.makedirs(caminho)
    return caminho


def normalizar_nome_arquivo(texto):
    return "".join(
        caractere for caractere in str(texto) if caractere.isalnum() or caractere in (" ", "_", "-")
    ).strip().replace(" ", "_")


def normalizar_texto_busca(texto):
    texto = unicodedata.normalize("NFD", str(texto or ""))
    texto = "".join(caractere for caractere in texto if unicodedata.category(caractere) != "Mn")
    return re.sub(r"\s+", " ", texto).strip().lower()


def postar_json_dashboard(url, payload, timeout=2):
    data = json.dumps(payload).encode("utf-8")
    requisicao = urllib_request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib_request.urlopen(requisicao, timeout=timeout) as resposta:
            resposta.read()
        return True
    except Exception:
        return False


def resetar_dashboard(arquivos_limpados):
    payload = {
        "runId": EXECUCAO_ID,
        "status": "starting",
        "stage": "Preparacao",
        "message": "Nova execucao iniciada.",
        "metrics": {
            "totalClients": 0,
            "processedClients": 0,
            "versionsCollected": 0,
            "representatives": 0,
            "filesGenerated": 0,
            "missingRepresentatives": 0,
        },
    }
    postar_json_dashboard(URL_AUTOMATION_RESET, payload)


def enviar_evento_dashboard(
    message=None,
    level="info",
    stage=None,
    status=None,
    metrics=None,
    increment_metrics=None,
    artifact=None,
    log=True,
):
    payload = {"runId": EXECUCAO_ID, "level": level, "log": log}

    if message is not None:
        payload["message"] = message
    if stage is not None:
        payload["stage"] = stage
    if status is not None:
        payload["status"] = status
    if metrics:
        payload["metrics"] = metrics
    if increment_metrics:
        payload["incrementMetrics"] = increment_metrics
    if artifact:
        payload["artifact"] = artifact

    postar_json_dashboard(URL_AUTOMATION_EVENT, payload)


def registrar_evento(
    mensagem,
    level="info",
    stage=None,
    status=None,
    metrics=None,
    increment_metrics=None,
    artifact=None,
    log=True,
):
    print(mensagem)
    enviar_evento_dashboard(
        message=mensagem,
        level=level,
        stage=stage,
        status=status,
        metrics=metrics,
        increment_metrics=increment_metrics,
        artifact=artifact,
        log=log,
    )


def limpar_arquivos_execucao_anterior():
    garantir_pasta(PASTA_SAIDAS)
    garantir_pasta(PASTA_PLANILHAS_SEPARADAS)

    arquivos_removidos = []
    for pasta in (PASTA_SAIDAS, PASTA_PLANILHAS_SEPARADAS):
        for caminho in glob(os.path.join(pasta, "*.xlsx")):
            if not os.path.isfile(caminho):
                continue

            try:
                os.remove(caminho)
                arquivos_removidos.append(caminho)
            except PermissionError:
                print(f"Arquivo em uso e nao removido: {caminho}")

    return arquivos_removidos


def digitar_senha(prompt="Senha: "):
    print(prompt, end="", flush=True)
    senha = ""
    while True:
        tecla = msvcrt.getch()
        if tecla in (b"\r", b"\n"):
            print()
            break
        if tecla == b"\x08":
            if senha:
                senha = senha[:-1]
                sys.stdout.write("\b \b")
                sys.stdout.flush()
            continue
        if tecla == b"\x03":
            raise KeyboardInterrupt

        senha += tecla.decode("utf-8", errors="ignore")
        sys.stdout.write("*")
        sys.stdout.flush()
    return senha


def obter_credenciais_iniciais():
    usuario_ambiente = os.environ.get("AUTOMACAO_USUARIO", "").strip()
    senha_ambiente = os.environ.get("AUTOMACAO_SENHA", "")

    if usuario_ambiente and senha_ambiente:
        registrar_evento(
            "Credenciais recebidas pelo painel web.",
            stage="Login",
            status="starting",
            log=False,
        )
        return usuario_ambiente, senha_ambiente, True

    print("Informe suas credenciais:")
    usuario = input("Usuario: ").strip()
    senha = digitar_senha("Senha: ")
    return usuario, senha, False


def fazer_login(driver, usuario, senha):
    wait = WebDriverWait(driver, 15)
    try:
        wait.until(EC.visibility_of_element_located((By.ID, "O18_id")))
        campo_usuario = wait.until(EC.element_to_be_clickable((By.ID, "O24_id-inputEl")))
        campo_usuario.clear()
        campo_usuario.send_keys(usuario)

        campo_senha = wait.until(EC.element_to_be_clickable((By.ID, "O20_id-inputEl")))
        campo_senha.clear()
        campo_senha.send_keys(senha)

        wait.until(EC.element_to_be_clickable((By.ID, "O34_id"))).click()
        time.sleep(2)

        msg_box_login = driver.find_elements(By.ID, "messagebox-1001")
        if msg_box_login and any(elemento.is_displayed() for elemento in msg_box_login):
            registrar_evento(
                "Mensagem de login invalido detectada.",
                level="warning",
                stage="Login",
                status="running",
            )
            return False

        msg_erro = driver.find_elements(By.XPATH, "//*[contains(text(), 'Login ou senha')]")
        if msg_erro and any(elemento.is_displayed() for elemento in msg_erro):
            registrar_evento("Login ou senha invalidos.", level="warning", stage="Login", status="running")
            return False

        registrar_evento("Login realizado com sucesso.", level="success", stage="Login", status="running")
        return True
    except Exception:
        return False


def criar_driver():
    garantir_pasta(PASTA_SAIDAS)
    registrar_evento(
        f"Navegando para o sistema: {URL_SISTEMA}",
        stage="Preparacao",
        status="starting",
        log=False,
    )

    chrome_options = webdriver.ChromeOptions()
    caminhos_brave = [
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
        os.path.expanduser(r"~\AppData\Local\BraveSoftware\Brave-Browser\Application\brave.exe"),
    ]

    for caminho in caminhos_brave:
        if os.path.exists(caminho):
            chrome_options.binary_location = caminho
            break

    chrome_options.add_argument("--ignore-certificate-errors")
    chrome_options.add_argument("--allow-running-insecure-content")
    chrome_options.add_argument(f"--unsafely-treat-insecure-origin-as-secure={URL_SISTEMA}")

    driver = webdriver.Chrome(options=chrome_options)
    driver.get(URL_SISTEMA)
    driver.maximize_window()

    try:
        WebDriverWait(driver, 3).until(EC.element_to_be_clickable((By.ID, "details-button"))).click()
        WebDriverWait(driver, 2).until(EC.element_to_be_clickable((By.ID, "proceed-link"))).click()
    except Exception:
        pass

    return driver


def abrir_botao_sair(driver):
    try:
        wait = WebDriverWait(driver, 10)
        btn = wait.until(EC.presence_of_element_located((By.ID, "O29C_id-btnEl")))
        driver.execute_script("arguments[0].click();", btn)
        registrar_evento("Botao sair clicado.", stage="Encerramento", status="running")
        time.sleep(1.5)
    except Exception:
        registrar_evento(
            "Nao foi possivel clicar no botao sair.",
            level="warning",
            stage="Encerramento",
            status="running",
        )


def abrir_cadastro_clientes(driver):
    wait = WebDriverWait(driver, 5)
    registrar_evento("Abrindo cadastro de clientes...", stage="Consulta", status="running")

    try:
        b1 = WebDriverWait(driver, 5).until(EC.element_to_be_clickable((By.ID, "O29C_id")))
        b1.click()
        time.sleep(1)
    except Exception:
        pass

    try:
        b2 = WebDriverWait(driver, 5).until(EC.element_to_be_clickable((By.ID, "O1BA_id")))
        b2.click()
        time.sleep(1.5)
    except Exception:
        pass

    btn = wait.until(EC.element_to_be_clickable((By.ID, "O8C_id")))
    btn.click()
    time.sleep(2.5)

    registrar_evento("Cadastro de clientes aberto.", level="success", stage="Consulta", status="running")


def ler_campo(driver, campo_id, timeout=15):
    try:
        el = WebDriverWait(driver, timeout).until(EC.presence_of_element_located((By.ID, campo_id)))
        valor = el.get_attribute("value") or el.text or ""
        return valor.strip()
    except Exception:
        return ""


def verificar_e_fechar_messagebox(driver):
    """
    Verifica se apareceu um messagebox de erro apos buscar o cliente
    (o mesmo tipo que aparece para a empresa 876).
    Se detectado, clica em OK e retorna True para sinalizar que o cliente deve ser pulado.
    """
    try:
        time.sleep(0.8)
        # Tenta encontrar o messagebox pelo ID padrao do ExtJS
        caixas = driver.find_elements(By.CSS_SELECTOR, "div.x-message-box")
        for caixa in caixas:
            if caixa.is_displayed():
                # Clica no botao OK da caixa de mensagem
                try:
                    btn_ok = caixa.find_element(By.XPATH, ".//a[contains(@class,'x-btn')]//span[text()='OK']/ancestor::a")
                    btn_ok.click()
                except Exception:
                    try:
                        btn_ok = caixa.find_element(By.XPATH, ".//a[contains(@class,'x-btn')]")
                        btn_ok.click()
                    except Exception:
                        pass
                time.sleep(0.5)
                return True
    except Exception:
        pass
    return False


def buscar_cliente(driver, codigo):
    wait = WebDriverWait(driver, 15)
    campo = wait.until(EC.element_to_be_clickable((By.ID, CAMPO_CODIGO_CLIENTE)))
    campo.click()
    campo.send_keys(Keys.CONTROL + "a")
    campo.send_keys(Keys.BACKSPACE)
    campo.send_keys(str(codigo))
    campo.send_keys(Keys.RETURN)
    time.sleep(2.5)


def clicar_aba_empresa(driver, wait):
    try:
        wait.until(EC.element_to_be_clickable((By.ID, ABA_EMPRESA))).click()
        time.sleep(1.0)
        return True
    except Exception as error:
        registrar_evento(
            f"Erro ao abrir aba Empresa: {str(error)[:100]}",
            level="warning",
            stage="Consulta",
            status="running",
        )
        return False


def clicar_aba_dados_adicionais(driver, wait):
    try:
        aba = wait.until(EC.element_to_be_clickable((By.ID, ABA_DADOS_ADICIONAIS)))
        aba.click()
        time.sleep(0.8)
        aba.click()

        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.ID, CAMPO_REPRESENTANTE))
        )
        time.sleep(1.2)
        return True
    except Exception as error:
        registrar_evento(
            f"Erro ao abrir aba Dados Adicionais: {str(error)[:100]}",
            level="warning",
            stage="Consulta",
            status="running",
        )
        return False


def ler_planilha_entrada(caminho):
    registrar_evento("Lendo planilha de entrada...", stage="Preparacao da lista", status="running")

    if not os.path.exists(caminho):
        registrar_evento(
            f"Planilha nao encontrada: {caminho}",
            level="error",
            stage="Preparacao da lista",
            status="error",
        )
        return None

    try:
        df = pd.read_excel(caminho, header=None)
        if df.empty:
            raise ValueError("A planilha de entrada esta vazia.")

        df = df.iloc[:, :3].copy()
        while df.shape[1] < 3:
            df[df.shape[1]] = ""

        primeira_linha = [normalizar_texto_busca(valor) for valor in df.iloc[0].tolist()]
        cabecalho_detectado = any("codigo" in valor for valor in primeira_linha) or any(
            "cliente" in valor for valor in primeira_linha
        )

        if cabecalho_detectado:
            df.columns = ["Codigo", "Empresa Planilha", "Ultimo Backup Planilha"]
            df = df.iloc[1:].copy()
        else:
            df.columns = ["Codigo", "Empresa Planilha", "Ultimo Backup Planilha"]

        df = df.dropna(subset=["Codigo"])
        df["Codigo"] = df["Codigo"].astype(str).str.replace(r"\D", "", regex=True)
        df = df[df["Codigo"] != ""]
        df["Empresa Planilha"] = df["Empresa Planilha"].fillna("").astype(str).str.strip()
        df["Ultimo Backup Planilha"] = df["Ultimo Backup Planilha"].fillna("")

        registrar_evento(
            f"{len(df)} clientes carregados da planilha.",
            stage="Preparacao da lista",
            status="running",
            metrics={"totalClients": len(df), "processedClients": 0},
        )
        return df.reset_index(drop=True)
    except Exception as error:
        registrar_evento(
            f"Erro ao ler planilha: {error}",
            level="error",
            stage="Preparacao da lista",
            status="error",
        )
        return None


def formatar_valor_planilha(valor):
    if pd.isna(valor):
        return ""
    if isinstance(valor, datetime):
        return valor.strftime("%d/%m/%Y %H:%M")
    return str(valor).strip()


def consultar_clientes(driver, df_clientes):
    wait = WebDriverWait(driver, 18)
    resultados = []
    total_clientes = len(df_clientes)
    versoes_coletadas = 0
    sem_representante = 0

    registrar_evento(
        "Iniciando consulta cliente a cliente.",
        stage="Consulta",
        status="running",
        metrics={
            "totalClients": total_clientes,
            "processedClients": 0,
            "versionsCollected": 0,
            "missingRepresentatives": 0,
        },
    )

    for index, row in df_clientes.iterrows():
        codigo = row["Codigo"]
        empresa_planilha = formatar_valor_planilha(row["Empresa Planilha"])
        ultimo_backup = formatar_valor_planilha(row["Ultimo Backup Planilha"])

        enviar_evento_dashboard(
            message=f"Consultando cliente {codigo} ({index + 1}/{total_clientes})",
            stage="Consulta",
            status="running",
            metrics={"processedClients": index + 1, "totalClients": total_clientes},
            log=False,
        )

        empresa_sistema = ""
        versao = ""
        representante = ""
        status_consulta = "OK"

        try:
            buscar_cliente(driver, codigo)

            # Verifica se apareceu messagebox de erro (igual ao que ocorre na empresa 876)
            if verificar_e_fechar_messagebox(driver):
                registrar_evento(
                    f"Cliente {codigo} ignorado: messagebox de erro detectado e fechado.",
                    level="warning",
                    stage="Consulta",
                    status="running",
                    metrics={
                        "processedClients": index + 1,
                        "totalClients": total_clientes,
                        "versionsCollected": versoes_coletadas,
                        "missingRepresentatives": sem_representante,
                    },
                )
                continue  # Pula este cliente - nao inclui no relatorio

            if clicar_aba_empresa(driver, wait):
                empresa_sistema = ler_campo(driver, CAMPO_EMPRESA)
                versao = ler_campo(driver, CAMPO_VERSAO)

            if clicar_aba_dados_adicionais(driver, wait):
                representante = ler_campo(driver, CAMPO_REPRESENTANTE)

            if versao:
                versoes_coletadas += 1
            else:
                status_consulta = "Versao nao encontrada"

            if not representante:
                sem_representante += 1
                status_consulta = (
                    "Versao nao encontrada e representante nao encontrado"
                    if not versao
                    else "Representante nao encontrado"
                )

            resultados.append(
                {
                    "Codigo": codigo,
                    "Empresa Planilha": empresa_planilha,
                    "Empresa Sistema": empresa_sistema or empresa_planilha,
                    "Ultimo Backup Planilha": ultimo_backup,
                    "Versao": versao,
                    "Representante": representante,
                    "Status Consulta": status_consulta,
                }
            )

            registrar_evento(
                f"Cliente {codigo} consultado. Versao: {versao or 'nao encontrada'} | Representante: {representante or 'nao encontrado'}",
                level="success" if status_consulta == "OK" else "warning",
                stage="Consulta",
                status="running",
                metrics={
                    "processedClients": index + 1,
                    "totalClients": total_clientes,
                    "versionsCollected": versoes_coletadas,
                    "missingRepresentatives": sem_representante,
                },
            )
        except Exception as error:
            mensagem_erro = f"Erro ao consultar cliente {codigo}: {error}"
            registrar_evento(
                mensagem_erro,
                level="error",
                stage="Consulta",
                status="running",
                metrics={
                    "processedClients": index + 1,
                    "totalClients": total_clientes,
                    "versionsCollected": versoes_coletadas,
                    "missingRepresentatives": sem_representante,
                },
            )

            resultados.append(
                {
                    "Codigo": codigo,
                    "Empresa Planilha": empresa_planilha,
                    "Empresa Sistema": empresa_sistema or empresa_planilha,
                    "Ultimo Backup Planilha": ultimo_backup,
                    "Versao": versao,
                    "Representante": representante,
                    "Status Consulta": f"Erro: {str(error)[:180]}",
                }
            )

    return pd.DataFrame(resultados)


def salvar_consolidado(df_resultado):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    caminho_saida = os.path.join(PASTA_SAIDAS, f"consolidado_clientes_{timestamp}.xlsx")
    df_resultado.to_excel(caminho_saida, index=False)

    registrar_evento(
        f"Consolidado gerado: {caminho_saida}",
        level="success",
        stage="Saidas",
        status="running",
        increment_metrics={"filesGenerated": 1},
        artifact={
            "type": "xlsx",
            "label": os.path.basename(caminho_saida),
            "path": caminho_saida,
        },
    )
    return caminho_saida


def separar_por_representante(df_resultado):
    registrar_evento("Separando planilhas por representante...", stage="Separacao", status="running")

    df_saida = df_resultado.copy()
    df_saida["Representante"] = df_saida["Representante"].fillna("").astype(str).str.strip()
    df_saida.loc[df_saida["Representante"] == "", "Representante"] = "SEM_REPRESENTANTE"

    representantes = sorted(df_saida["Representante"].unique())

    for representante in representantes:
        df_rep = df_saida[df_saida["Representante"] == representante].copy()
        nome_arquivo = f"{normalizar_nome_arquivo(representante)}.xlsx"
        caminho_saida = os.path.join(PASTA_PLANILHAS_SEPARADAS, nome_arquivo)
        df_rep.to_excel(caminho_saida, index=False)

        enviar_evento_dashboard(
            message=f"Planilha separada para {representante}.",
            stage="Separacao",
            status="running",
            increment_metrics={"filesGenerated": 1},
            artifact={
                "type": "xlsx",
                "label": nome_arquivo,
                "path": caminho_saida,
            },
            log=True,
        )

    registrar_evento(
        f"Separacao concluida para {len(representantes)} representantes.",
        level="success",
        stage="Separacao",
        status="running",
        metrics={"representatives": len(representantes)},
    )


def main():
    global EXECUCAO_ID

    EXECUCAO_ID = datetime.now().strftime("%Y%m%d%H%M%S")

    arquivos_removidos = limpar_arquivos_execucao_anterior()
    resetar_dashboard(len(arquivos_removidos))

    registrar_evento(
        f"Planilha configurada para leitura: {CAMINHO_PLANILHA_ENTRADA}",
        level="info",
        stage="Preparacao",
        status="starting",
    )

    if arquivos_removidos:
        registrar_evento(
            f"Arquivos antigos removidos no inicio da execucao: {len(arquivos_removidos)}.",
            level="info",
            stage="Preparacao",
            status="starting",
        )

    usuario, senha, credenciais_via_painel = obter_credenciais_iniciais()
    driver = None
    status_final = "completed"
    mensagem_final = "Execucao concluida."

    try:
        df_clientes = ler_planilha_entrada(CAMINHO_PLANILHA_ENTRADA)
        if df_clientes is None or df_clientes.empty:
            raise RuntimeError("Nao foi possivel ler clientes validos na planilha de entrada.")

        registrar_evento("Abrindo navegador do sistema...", stage="Login", status="running")
        driver = criar_driver()

        login_sucesso = False
        while not login_sucesso:
            if fazer_login(driver, usuario, senha):
                login_sucesso = True
            else:
                if credenciais_via_painel:
                    raise RuntimeError("Credenciais informadas no painel sao invalidas.")

                print("\nCredenciais incorretas. Informe novamente.\n")
                try:
                    driver.refresh()
                    time.sleep(2.5)
                except Exception:
                    pass
                usuario = input("Usuario: ").strip()
                senha = digitar_senha("Senha: ")

        abrir_cadastro_clientes(driver)
        df_resultado = consultar_clientes(driver, df_clientes)
        salvar_consolidado(df_resultado)
        separar_por_representante(df_resultado)
        abrir_botao_sair(driver)
        mensagem_final = "Consolidado e planilhas por representante gerados com sucesso."
    except Exception as error:
        status_final = "error"
        mensagem_final = f"Erro geral: {error}"
        registrar_evento(mensagem_final, level="error", stage="Execucao", status="error")
    finally:
        if driver is not None:
            registrar_evento("Encerrando navegador do sistema...", stage="Encerramento", status="running")
            time.sleep(2)
            try:
                driver.quit()
            except Exception:
                pass

    registrar_evento(
        mensagem_final,
        level="success" if status_final == "completed" else "error",
        stage="Concluido" if status_final == "completed" else "Falha",
        status=status_final,
    )


if __name__ == "__main__":
    main()