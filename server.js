const express = require('express');
const fs = require('fs');
const http = require('http');
const path = require('path');
const { spawn } = require('child_process');
const { Server } = require('socket.io');

const app = express();
const server = http.createServer(app);
const io = new Server(server);

const port = Number(process.env.PORT || 2603);
const MAX_AUTOMATION_LOGS = 250;
const MAX_AUTOMATION_ARTIFACTS = 60;
const INPUT_SPREADSHEET = process.env.AUTOMACAO_ENTRADA_XLSX || 'C:\\Users\\Admin\\Desktop\\atualizado.xlsx';
const AUTOMATION_SCRIPT_PATH = path.join(__dirname, 'processar_atualizado.py');
const PUBLIC_DIR = path.join(__dirname, 'public');

function resolvePythonExecutable() {
    const candidates = [
        path.join(__dirname, '.venv', 'Scripts', 'python.exe'),
        path.join(process.env.USERPROFILE || '', 'Desktop', 'Automacao', '.venv', 'Scripts', 'python.exe'),
        'python'
    ];

    for (const candidate of candidates) {
        if (candidate === 'python' || fs.existsSync(candidate)) {
            return candidate;
        }
    }

    return 'python';
}

const PYTHON_EXECUTABLE = resolvePythonExecutable();

app.use(express.json({ limit: '1mb' }));
app.use(express.static(PUBLIC_DIR));

let automationProcess = null;
let automationStopRequested = false;

function createAutomationState(overrides = {}) {
    return {
        runId: null,
        status: 'idle',
        stage: 'Aguardando processamento',
        message: 'Nenhuma execucao iniciada.',
        startedAt: null,
        finishedAt: null,
        lastUpdatedAt: new Date().toISOString(),
        inputSpreadsheet: INPUT_SPREADSHEET,
        systemUrl: process.env.AUTOMACAO_URL_SISTEMA || 'http://192.168.1.11:8078',
        fields: {
            version: 'O2EC_id-inputEl',
            representative: 'O340_id-inputEl'
        },
        metrics: {
            totalClients: 0,
            processedClients: 0,
            versionsCollected: 0,
            representatives: 0,
            filesGenerated: 0,
            missingRepresentatives: 0
        },
        artifacts: [],
        logs: [],
        ...overrides
    };
}

let automationState = createAutomationState();

function getPanelState() {
    return {
        automation: automationState,
        serverTime: new Date().toISOString(),
        pythonExecutable: PYTHON_EXECUTABLE
    };
}

function emitPanelState(target = io) {
    target.emit('panel-state', getPanelState());
}

function emitAutomationState() {
    io.emit('automation-state', automationState);
    emitPanelState();
}

function isAutomationProcessRunning() {
    return Boolean(automationProcess && automationProcess.exitCode === null && !automationProcess.killed);
}

function isAutomationBusy() {
    return isAutomationProcessRunning() || ['starting', 'running'].includes(automationState.status);
}

function mergeAutomationMetrics(metrics = {}) {
    for (const [key, value] of Object.entries(metrics)) {
        const parsedValue = Number(value);
        if (Number.isFinite(parsedValue)) {
            automationState.metrics[key] = parsedValue;
        }
    }
}

function incrementAutomationMetrics(delta = {}) {
    for (const [key, value] of Object.entries(delta)) {
        const parsedValue = Number(value);
        if (!Number.isFinite(parsedValue)) continue;

        const currentValue = Number(automationState.metrics[key] || 0);
        automationState.metrics[key] = currentValue + parsedValue;
    }
}

function addAutomationLog({ message, level = 'info', stage }) {
    if (!message) return;

    automationState.logs.unshift({
        id: `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`,
        message,
        level,
        stage: stage || automationState.stage,
        timestamp: new Date().toISOString()
    });

    automationState.logs = automationState.logs.slice(0, MAX_AUTOMATION_LOGS);
}

function addAutomationArtifact(artifact) {
    if (!artifact?.label) return;

    automationState.artifacts.unshift({
        id: `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`,
        type: artifact.type || 'file',
        label: artifact.label,
        path: artifact.path || '',
        timestamp: new Date().toISOString()
    });

    automationState.artifacts = automationState.artifacts.slice(0, MAX_AUTOMATION_ARTIFACTS);
}

function resetAutomationState(payload = {}) {
    automationStopRequested = false;
    automationState = createAutomationState({
        runId: payload.runId || null,
        status: payload.status || 'starting',
        stage: payload.stage || 'Preparacao',
        message: payload.message || 'Nova execucao iniciada.',
        startedAt: payload.startedAt || new Date().toISOString(),
        finishedAt: null,
        lastUpdatedAt: new Date().toISOString()
    });

    if (payload.metrics) {
        mergeAutomationMetrics(payload.metrics);
    }

    addAutomationLog({
        message: automationState.message,
        level: payload.level || 'info',
        stage: automationState.stage
    });

    emitAutomationState();
}

function applyAutomationEvent(payload = {}) {
    if (payload.runId) automationState.runId = payload.runId;
    if (payload.status) automationState.status = payload.status;
    if (payload.stage) automationState.stage = payload.stage;
    if (payload.message) automationState.message = payload.message;
    if (payload.metrics) mergeAutomationMetrics(payload.metrics);
    if (payload.incrementMetrics) incrementAutomationMetrics(payload.incrementMetrics);
    if (payload.artifact) addAutomationArtifact(payload.artifact);

    automationState.lastUpdatedAt = new Date().toISOString();

    if (automationState.status === 'completed' || automationState.status === 'error' || automationState.status === 'stopped') {
        automationState.finishedAt = automationState.lastUpdatedAt;
    } else if (!automationState.startedAt) {
        automationState.startedAt = automationState.lastUpdatedAt;
    }

    if (payload.message && payload.log !== false) {
        addAutomationLog({
            message: payload.message,
            level: payload.level || 'info',
            stage: payload.stage || automationState.stage
        });
    }

    emitAutomationState();
}

function stopAutomationProcess() {
    const child = automationProcess;

    if (!child || child.exitCode !== null || child.killed) {
        return false;
    }

    automationStopRequested = true;

    if (process.platform === 'win32' && child.pid) {
        const killer = spawn('taskkill', ['/pid', String(child.pid), '/T', '/F'], {
            windowsHide: true,
            stdio: 'ignore'
        });

        killer.on('error', (error) => {
            console.error('Erro ao encerrar processo com taskkill:', error.message);
            try {
                child.kill();
            } catch (killError) {
                console.error('Erro no fallback de encerramento:', killError.message);
            }
        });

        return true;
    }

    try {
        return child.kill('SIGTERM');
    } catch (error) {
        console.error('Erro ao encerrar processo:', error.message);
        return false;
    }
}

function pipeAutomationOutput(stream, logger) {
    if (!stream) return;

    let buffer = '';
    stream.setEncoding('utf8');

    stream.on('data', (chunk) => {
        buffer += chunk;
        const lines = buffer.split(/\r?\n/);
        buffer = lines.pop() || '';

        for (const line of lines) {
            const trimmedLine = line.trim();
            if (trimmedLine) {
                logger(trimmedLine);
            }
        }
    });

    stream.on('end', () => {
        const trimmedLine = buffer.trim();
        if (trimmedLine) {
            logger(trimmedLine);
        }
    });
}

function startAutomationProcess({ usuario, senha }) {
    automationStopRequested = false;

    const child = spawn(PYTHON_EXECUTABLE, ['-u', AUTOMATION_SCRIPT_PATH], {
        cwd: __dirname,
        env: {
            ...process.env,
            AUTOMACAO_SERVER_URL: process.env.AUTOMACAO_SERVER_URL || `http://localhost:${port}`,
            AUTOMACAO_USUARIO: usuario,
            AUTOMACAO_SENHA: senha,
            AUTOMACAO_ENTRADA_XLSX: INPUT_SPREADSHEET
        },
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe']
    });

    automationProcess = child;

    pipeAutomationOutput(child.stdout, (line) => {
        console.log(`[automacao] ${line}`);
    });

    pipeAutomationOutput(child.stderr, (line) => {
        console.error(`[automacao][erro] ${line}`);
    });

    child.on('error', (error) => {
        if (automationProcess === child) {
            automationProcess = null;
        }

        console.error('Erro ao iniciar automacao:', error.message);
        applyAutomationEvent({
            status: 'error',
            stage: 'Inicializacao',
            message: `Falha ao iniciar o processo: ${error.message}`,
            level: 'error'
        });
    });

    child.on('close', (code, signal) => {
        if (automationProcess === child) {
            automationProcess = null;
        }

        const exitDescription = signal ? `sinal ${signal}` : `codigo ${code}`;
        console.log(`Processo finalizado com ${exitDescription}.`);

        if (automationStopRequested) {
            automationStopRequested = false;
            applyAutomationEvent({
                status: 'stopped',
                stage: 'Interrompido',
                message: 'Processo interrompido manualmente.',
                level: 'warning'
            });
        } else if (!['completed', 'error', 'stopped'].includes(automationState.status)) {
            const success = code === 0;
            applyAutomationEvent({
                status: success ? 'completed' : 'error',
                stage: success ? 'Concluido' : 'Falha',
                message: success
                    ? 'Processo finalizado.'
                    : `Processo encerrado inesperadamente (${exitDescription}).`,
                level: success ? 'success' : 'error'
            });
        } else {
            emitPanelState();
        }
    });

    return child;
}

io.on('connection', (socket) => {
    socket.emit('automation-state', automationState);
    emitPanelState(socket);
});

app.get('/panel-state', (req, res) => {
    res.json(getPanelState());
});

app.get('/automation-state', (req, res) => {
    res.json(automationState);
});

app.post('/automation/reset', (req, res) => {
    resetAutomationState(req.body || {});
    res.json({ success: true });
});

app.post('/automation/event', (req, res) => {
    applyAutomationEvent(req.body || {});
    res.json({ success: true });
});

app.post('/automation/clear-events', (req, res) => {
    const cleared = automationState.logs.length;
    automationState.logs = [];
    emitAutomationState();
    res.json({ success: true, cleared });
});

app.post('/automation/start', (req, res) => {
    const usuario = String(req.body?.usuario || '').trim();
    const senha = String(req.body?.senha || '');

    if (!usuario) {
        return res.status(400).json({ error: 'Usuario obrigatorio' });
    }

    if (!senha) {
        return res.status(400).json({ error: 'Senha obrigatoria' });
    }

    if (!fs.existsSync(AUTOMATION_SCRIPT_PATH)) {
        return res.status(500).json({ error: 'Script da automacao nao encontrado' });
    }

    if (!fs.existsSync(INPUT_SPREADSHEET)) {
        return res.status(500).json({ error: `Planilha de entrada nao encontrada: ${INPUT_SPREADSHEET}` });
    }

    if (isAutomationBusy()) {
        return res.status(409).json({ error: 'Ja existe uma automacao em andamento' });
    }

    resetAutomationState({
        runId: `web-${Date.now()}`,
        status: 'starting',
        stage: 'Inicializacao',
        message: 'Processo solicitado pelo painel. Preparando consulta da planilha...'
    });

    try {
        startAutomationProcess({ usuario, senha });
        return res.status(202).json({ success: true });
    } catch (error) {
        applyAutomationEvent({
            status: 'error',
            stage: 'Inicializacao',
            message: `Falha ao iniciar o processo: ${error.message}`,
            level: 'error'
        });
        return res.status(500).json({ error: error.message || 'Falha ao iniciar o processo' });
    }
});

app.post('/automation/stop', (req, res) => {
    if (!isAutomationProcessRunning() || !['starting', 'running'].includes(automationState.status)) {
        return res.status(409).json({ error: 'Nenhuma automacao em andamento' });
    }

    if (!stopAutomationProcess()) {
        return res.status(500).json({ error: 'Nao foi possivel interromper o processo' });
    }

    applyAutomationEvent({
        stage: 'Interrompendo',
        message: 'Solicitacao de parada enviada. Encerrando automacao...',
        level: 'warning'
    });

    return res.status(202).json({ success: true });
});

server.listen(port, () => {
    console.log(`Painel rodando em http://localhost:${port}`);
    console.log(`Planilha monitorada: ${INPUT_SPREADSHEET}`);
    console.log(`Python selecionado: ${PYTHON_EXECUTABLE}`);
});

