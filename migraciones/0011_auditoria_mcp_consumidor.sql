-- Un token por consumidor en el MCP (adenda 1 del ADR 0004, #32). La aplica actas_owner al arrancar. Solo añade: se puede aplicar
-- dos veces. Cada llamada guarda el consumidor que la hizo: «compartido» (`ACTAS_MCP_TOKEN_SHA256`) o el del sufijo en minúsculas
-- (`ACTAS_MCP_TOKEN_SHA256_PASARELA` → «pasarela»). El nombre, nunca el token ni su hash. Las filas anteriores quedan como
-- «compartido», el único consumidor que había.
ALTER TABLE auditoria_mcp
    ADD COLUMN IF NOT EXISTS consumidor text NOT NULL DEFAULT 'compartido'
        CONSTRAINT auditoria_mcp_consumidor_valido CHECK (consumidor ~ '^[a-z][a-z0-9_]{0,31}$');

-- El panel inserta también esa columna (los GRANT por columna se suman a los de la 0010); sigue sin poder leer, modificar ni borrar.
GRANT INSERT (herramienta, resultado, duracion_ms, consumidor) ON auditoria_mcp TO actas_panel;
