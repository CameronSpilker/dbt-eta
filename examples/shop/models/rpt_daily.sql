-- depends_on: {{ ref('fct_orders') }}
-- depends_on: {{ ref('fct_sessions') }}
select 1 as id, {{ busy(5000) }}
