-- O gold_mando e o gold_intervalo_final recortam os mesmos jogos por criterios
-- diferentes — mando num, situacao de intervalo no outro. Somados, os dois tem
-- que devolver a mesma campanha que o gold_time_temporada.
--
-- Se um deles perder ou duplicar jogo, o total deixa de fechar. E o tipo de
-- erro que passa despercebido: cada tela isolada continua plausivel, e so a
-- comparacao entre elas denuncia.
--
-- O intervalo entra com tolerancia de 2 jogos porque duas partidas da base nao
-- tem placar de intervalo e ficam de fora daquele model de proposito.

with por_mando as (

    select time_id, league_id, season, sum(jogos) as jogos, sum(pontos) as pontos
    from {{ ref('gold_mando') }}
    group by all

),

por_intervalo as (

    select time_id, league_id, season, sum(jogos) as jogos
    from {{ ref('gold_intervalo_final') }}
    group by all

),

temporada as (

    select time_id, league_id, season, jogos, pontos
    from {{ ref('gold_time_temporada') }}

)

select
    temporada.time_id,
    temporada.league_id,
    temporada.season,
    temporada.jogos           as jogos_na_temporada,
    por_mando.jogos           as jogos_por_mando,
    por_mando.pontos          as pontos_por_mando,
    temporada.pontos          as pontos_na_temporada,
    por_intervalo.jogos       as jogos_por_intervalo
from temporada
left join por_mando using (time_id, league_id, season)
left join por_intervalo using (time_id, league_id, season)
where por_mando.jogos is distinct from temporada.jogos
   or por_mando.pontos is distinct from temporada.pontos
   or temporada.jogos - coalesce(por_intervalo.jogos, 0) > 2
