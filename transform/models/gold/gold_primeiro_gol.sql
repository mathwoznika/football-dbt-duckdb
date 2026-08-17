-- O que sair na frente vale.
-- Grao: (time, competicao, temporada, situacao do primeiro gol).
--
-- E a leitura mais dramatica que a base sustenta: marcando primeiro o Coritiba
-- tem 74,1% de aproveitamento, sofrendo primeiro cai para 20,2%. Mais de tres
-- vezes, e nenhuma tela dizia isso.
--
-- COBERTURA PARCIAL, e aqui a ressalva e severa. Saber QUEM marcou primeiro
-- exige o lance a lance, que so existe para os 168 jogos do Coritiba — de
-- 1.746. Diferente do mando e da matriz de intervalo, esta analise nao vale
-- para os outros 152 clubes, e a tela precisa dizer isso.
--
-- Nao da para inferir do placar do intervalo: 2 a 1 no intervalo nao diz quem
-- abriu. So o evento sabe.
--
-- ATRIBUICAO DO GOL CONTRA, ja verificada no gold_gol_origem: a API credita o
-- evento ao time que se BENEFICIA. Isso e exatamente o que se quer aqui —
-- quem saiu na frente no placar foi quem se beneficiou, independentemente de
-- quem tocou na bola.

with com_evento as (

    select distinct fixture_id from {{ ref('gold_partida_evento') }}

),

jogos as (

    select jogos.*
    from {{ ref('silver_partida_time') }} as jogos
    join com_evento using (fixture_id)

),

-- Quem abriu o placar em cada partida. O desempate por team_id importa: dois
-- gols no mesmo minuto sao raros mas possiveis, e sem criterio total a escolha
-- variaria entre execucoes — o mesmo problema de ordenacao que ja mordeu a API.
primeiro as (

    select
        fixture_id,
        team_id as time_do_primeiro,
        minuto  as minuto_do_primeiro
    from {{ ref('gold_partida_evento') }}
    where tipo = 'Goal'
    qualify row_number() over (
        partition by fixture_id
        order by minuto, coalesce(acrescimo, 0), team_id
    ) = 1

),

classificado as (

    select
        jogos.*,
        primeiro.minuto_do_primeiro,
        case
            when primeiro.time_do_primeiro is null then 'sem gol na partida'
            when primeiro.time_do_primeiro = jogos.time_id then 'marcou primeiro'
            else 'sofreu primeiro'
        end as situacao,
        case
            when primeiro.time_do_primeiro is null then 3
            when primeiro.time_do_primeiro = jogos.time_id then 1
            else 2
        end as ordem_situacao
    from jogos
    left join primeiro using (fixture_id)

)

select
    time_id,
    time_nome,
    league_id,
    league_nome,
    season,
    situacao,
    ordem_situacao,

    count(*)                                          as jogos,
    sum(case when resultado = 'V' then 1 else 0 end)  as vitorias,
    sum(case when resultado = 'E' then 1 else 0 end)  as empates,
    sum(case when resultado = 'D' then 1 else 0 end)  as derrotas,

    sum(pontos)                                       as pontos,
    round(100.0 * sum(pontos) / (count(*) * 3), 1)    as aproveitamento_pct,

    -- Nulo em "sem gol na partida", que e a resposta honesta: nao houve
    -- primeiro gol para cronometrar.
    round(avg(minuto_do_primeiro), 1)                 as minuto_medio,

    sum(gols_pro)                                     as gols_pro,
    sum(gols_contra)                                  as gols_contra

from classificado
group by all
