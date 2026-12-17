-- Partidas que ainda nao terminaram, na perspectiva de cada time.
-- Grao: (jogo, time). Duas linhas por partida, como no silver_partida_time.
--
-- POR QUE UM MART SO PARA ISSO. O gold_partida ja tem todos os jogos, encerrados
-- ou nao — ele le o bronze_fixtures_liga sem filtro de status. Mas ele esta no
-- formato da fonte, com colunas "casa" e "fora", e "o proximo jogo do Coritiba"
-- exigiria testar os dois lados em toda consulta. Aqui vira um `where time_id`.
--
-- HOJE ESTE MART NASCE VAZIO, e isso e o esperado: o plano Free so libera ate
-- 2024 e todas as temporadas em disco estao encerradas. Ele existe para que o
-- dia em que a temporada corrente entrar nao precise de model novo — a tela
-- acende sozinha. Endpoint sem dado devolve lista vazia, nao 404.
--
-- ENTRA JOGO EM ANDAMENTO TAMBEM. O criterio e "nao terminou", nao "nao
-- comecou": um jogo rolando agora e a informacao mais quente que existe, e
-- esconde-lo aqui obrigaria uma segunda consulta para achar. Quem separa e a
-- coluna `status`, que a tela usa para dizer "ao vivo" em vez de uma data.
--
-- Os desfechos administrativos (CANC, AWD, WO, ABD) contam como terminados: o
-- jogo nao vai acontecer, entao anuncia-lo como proximo seria mentira. Mesma
-- lista do TERMINAL no extrair.py, e pelo mesmo motivo.

with jogos as (

    select * from {{ ref('gold_partida') }}
    where status not in ('FT', 'AET', 'PEN', 'CANC', 'AWD', 'WO', 'ABD')

),

visao_casa as (

    select
        fixture_id, data_hora_utc, data, season, league_id, league_nome,
        rodada, status, estadio,
        time_casa_id    as time_id,
        time_casa       as time_nome,
        time_casa_logo  as time_logo,
        'casa'          as mando,
        time_fora_id    as adversario_id,
        time_fora       as adversario_nome,
        time_fora_logo  as adversario_logo
    from jogos

),

visao_fora as (

    select
        fixture_id, data_hora_utc, data, season, league_id, league_nome,
        rodada, status, estadio,
        time_fora_id    as time_id,
        time_fora       as time_nome,
        time_fora_logo  as time_logo,
        'fora'          as mando,
        time_casa_id    as adversario_id,
        time_casa       as adversario_nome,
        time_casa_logo  as adversario_logo
    from jogos

)

select * from visao_casa
union all
select * from visao_fora
