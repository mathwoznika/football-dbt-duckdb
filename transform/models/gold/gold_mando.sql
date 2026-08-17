-- Desempenho como mandante e como visitante.
-- Grao: (time, competicao, temporada, mando).
--
-- A base ja guardava `pontos_casa` e `pontos_fora` no gold_time_temporada, mas
-- so isso: vitorias, gols e aproveitamento separados por mando nao existiam em
-- lugar nenhum. E a assimetria e a maior desta base — o Coritiba soma 57,8% de
-- aproveitamento em casa contra 30,6% fora, quase o dobro.
--
-- FORMATO LONGO, uma linha por mando, e nao colunas `casa_*` e `fora_*` na
-- mesma linha. E a mesma escolha do silver_partida_time e pelo mesmo motivo:
-- comparar os dois lados vira leitura de duas linhas, e acrescentar uma metrica
-- e uma coluna nova em vez de duas.
--
-- NAO DEPENDE DA ONDA 3. Sai do placar, entao cobre os 1.746 jogos e os 153
-- times, sem nenhuma ressalva de amostra.

with jogos as (

    select * from {{ ref('silver_partida_time') }}

)

select
    time_id,
    time_nome,
    league_id,
    league_nome,
    season,
    mando,

    count(*)                                              as jogos,
    sum(case when resultado = 'V' then 1 else 0 end)      as vitorias,
    sum(case when resultado = 'E' then 1 else 0 end)      as empates,
    sum(case when resultado = 'D' then 1 else 0 end)      as derrotas,

    sum(gols_pro)                                         as gols_pro,
    sum(gols_contra)                                      as gols_contra,
    sum(saldo)                                            as saldo,
    round(avg(gols_pro), 2)                               as gols_por_jogo,
    round(avg(gols_contra), 2)                            as gols_sofridos_por_jogo,

    sum(pontos)                                           as pontos,
    round(100.0 * sum(pontos) / (count(*) * 3), 1)        as aproveitamento_pct,

    count(*) filter (where gols_contra = 0)               as jogos_sem_sofrer_gol,
    count(*) filter (where gols_pro = 0)                  as jogos_sem_marcar,

    min(data_hora_utc)::date                              as primeiro_jogo,
    max(data_hora_utc)::date                              as ultimo_jogo

from jogos
group by all
