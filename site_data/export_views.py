# Databricks notebook source
# Reads the reporting views in Snowflake as the report user and returns them as one
# compressed JSON text. Save the decoded result as site_data/export.json and run build.mjs.
# It needs snowflake-connector-python and the secret scope kv-carboncap.
import json,gzip,base64,snowflake.connector as sc
from cryptography.hazmat.primitives import serialization as s
pem=dbutils.secrets.get('kv-carboncap','snowflake-reporter-private-key')
der=s.load_pem_private_key(pem.encode(),None).private_bytes(s.Encoding.DER,s.PrivateFormat.PKCS8,s.NoEncryption())
k=sc.connect(account=dbutils.secrets.get('kv-carboncap','snowflake-account'),user='CARBON_REPORTER_SVC',private_key=der,role='CARBON_REPORTER',warehouse='CARBON_WH',database='CARBON_CAPITAL',schema='MARTS').cursor()
def g(q):
    k.execute(q); c=[d[0].lower() for d in k.description]; return {'c':c,'r':[list(r) for r in k.fetchall()]}
o={}
o['status']=g('select * from V_DATA_STATUS')
o['monthly']=g("select e.month_start m,e.subsector s,case when c.is_listed then 1 when c.company_id=0 then 0 else -1 end o,sum(e.emissions_reported_tco2e) rep,sum(e.emissions_assumed_tco2e) ass,sum(e.emissions_unattributed_tco2e) un,sum(e.emissions_tco2e) tot from V_EMISSIONS_MONTHLY e join V_COMPANY c using(company_id) group by all order by 1,2,3")
o['plants']=g("with t as (select facility_key from V_FACILITY_YEAR where year=2025 and is_facility and latitude is not null qualify row_number() over(order by emissions_tco2e desc)<=600 union select facility_key from V_FACILITY_YEAR where year between 2021 and 2024 and is_facility and latitude is not null qualify row_number() over(partition by year order by emissions_tco2e desc)<=300 union select facility_key from V_FACILITY_YEAR where year between 2021 and 2025 and latitude is not null and largest_owner not in ('No listed owner','Owner unknown') and emissions_tco2e>0) select facility_key k,facility_name n,subsector s,latitude la,longitude lo,year y,emissions_tco2e e,largest_owner w from V_FACILITY_YEAR join t using(facility_key) where year<=2025 order by 1,6")
o['plants_all']=g("select year,count(distinct facility_key) n,sum(emissions_tco2e) t from V_FACILITY_YEAR where is_facility group by 1 order by 1")
o['league']=g('select * from V_COMPANY_LEAGUE order by year,company_id')
o['market']=g('select company_id,emissions_year,next_year_return,next_year_volatility,price_status,return_until from V_CARBON_VS_MARKET order by 2,1')
o['comparison']=g('select * from V_PORTFOLIO_COMPARISON order by year')
o['psector']=g('select * from V_PORTFOLIO_SECTOR order by 1,2,3')
o['holding']=g('select portfolio_name,year,ticker,company_name,sector_name,weight,carbon_intensity,contribution,contribution_share from V_PORTFOLIO_HOLDING order by 1,2,9 desc nulls last')
o['company']=g('select * from V_COMPANY order by 1')
dbutils.notebook.exit(base64.b64encode(gzip.compress(json.dumps(o,default=str).encode())).decode())
