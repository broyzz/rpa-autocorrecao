-- Execuções do robô e consertos. Os checkpoints do LangGraph ficam em tabelas próprias.

CREATE TABLE IF NOT EXISTS execucoes (
    id uuid PRIMARY KEY,
    referencia text NOT NULL,
    pedido jsonb NOT NULL,
    situacao text NOT NULL DEFAULT 'em_andamento'
        CHECK (situacao IN ('em_andamento', 'aguardando', 'concluido', 'recusado', 'escalado')),
    numero text,  -- do pedido criado no site
    classe text,  -- tipo da última falha
    motivo text,
    criada_em timestamptz NOT NULL DEFAULT now(),
    atualizada_em timestamptz NOT NULL DEFAULT now()
);

-- Um pedido não tem duas execuções abertas ao mesmo tempo.
CREATE UNIQUE INDEX IF NOT EXISTS execucao_aberta ON execucoes (referencia)
    WHERE situacao IN ('em_andamento', 'aguardando');

CREATE TABLE IF NOT EXISTS consertos (
    id uuid PRIMARY KEY,
    execucao_id uuid NOT NULL REFERENCES execucoes,
    passo text NOT NULL,
    elemento text NOT NULL,
    antes jsonb NOT NULL,
    depois jsonb NOT NULL,
    motivo text NOT NULL,  -- explicação do modelo
    teste jsonb NOT NULL,
    propostas int NOT NULL,  -- quantas foram feitas até esta passar no teste
    modelo text NOT NULL,
    custo_usd double precision,
    evidencia_id uuid NOT NULL,
    situacao text NOT NULL DEFAULT 'pendente'
        CHECK (situacao IN ('pendente', 'aprovado', 'recusado', 'aplicado', 'nao_aplicado')),
    comentario text,
    publicacao text,  -- endereço do pull request ou caminho do arquivo de diferenças
    criado_em timestamptz NOT NULL DEFAULT now(),
    decidido_em timestamptz
);

CREATE TABLE IF NOT EXISTS acessos_bloqueados (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    execucao_id uuid NOT NULL REFERENCES execucoes,
    etapa text NOT NULL,  -- robo ou teste
    url text NOT NULL,
    registrado_em timestamptz NOT NULL DEFAULT now()
);
