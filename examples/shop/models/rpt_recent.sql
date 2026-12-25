{{ config(materialized='view') }}

select * from {{ ref('rpt_daily') }} order by id desc limit 30
