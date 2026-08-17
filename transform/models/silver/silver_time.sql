-- Dimensao de times. Uma linha por clube.
--
-- O bronze_teams repete o mesmo time em cada liga e temporada em que ele
-- apareceu (o Coritiba aparece 9 vezes). Aqui fica so o registro mais recente,
-- porque nome, estadio e capacidade mudam com o tempo e a gente quer o atual.
--
-- O qualify e um where que roda DEPOIS da window function — sem ele seria
-- preciso uma subquery so para filtrar o row_number.

with times as (

    select * from {{ ref('bronze_teams') }}

)

select
    team_id,
    team_nome,
    team_codigo,
    pais,
    fundacao,
    selecao,
    logo_url,
    venue_id,
    estadio,
    estadio_imagem,
    endereco,
    cidade,
    capacidade,
    gramado,
    season as season_do_registro
from times
-- Desempate por season DESC e depois por league_id: o mesmo clube pode aparecer
-- em duas competicoes na mesma temporada, e sem o segundo criterio a linha
-- escolhida seria arbitraria — o mesmo problema de ordenacao sem desempate que
-- ja mordeu a API.
qualify row_number() over (
    partition by team_id order by season desc, league_id
) = 1
