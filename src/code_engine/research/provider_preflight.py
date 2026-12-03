"""Unpaid provider credential/model and current price checks before reservation."""
from datetime import datetime, timezone
from decimal import Decimal
from html.parser import HTMLParser
import hashlib
import json
import os
import urllib.error
import urllib.request
from .storage import atomic

PRICING_URL='https://api-docs.deepseek.com/quick_start/pricing/'
MODELS_URL='https://api.deepseek.com/models'


class PriceRows(HTMLParser):
    def __init__(self):
        super().__init__();self.rows=[];self.row=None;self.cell=None
    def handle_starttag(self,tag,attrs):
        if tag=='tr':self.row=[]
        if tag in ('td','th'):self.cell=''
    def handle_data(self,data):
        if self.cell is not None:self.cell+=data
    def handle_endtag(self,tag):
        if tag in ('td','th') and self.cell is not None:
            if self.row is not None:self.row.append(' '.join(self.cell.split()))
            self.cell=None
        if tag=='tr' and self.row is not None:self.rows.append(self.row);self.row=None


def flash_prices(raw):
    parser=PriceRows();parser.feed(raw.decode('utf-8'))
    rows=parser.rows
    if not rows or rows[0][0]!='MODEL' or not rows[0][1].startswith('deepseek-flash'):
        raise ValueError('current_pricing_table_layout_or_model_changed')
    kind=None;prices={}
    for row in rows:
        text=' '.join(row)
        if '1M INPUT TOKENS(CACHE MISS)' in text:kind='input'
        elif '1M OUTPUT TOKENS' in text:kind='output'
        elif '1M INPUT TOKENS(CACHE HIT)' in text:kind=None
        if row[0]=='PEAK' and kind:
            prices[kind]=Decimal(row[1].removeprefix('$'));kind=None
        if row[0]=='MODEL VERSION':prices['model_version']=row[1]
    if not all(k in prices for k in ('input','output','model_version')):
        raise ValueError('current_verified_peak_prices_missing')
    return prices


def check(config, directory, *, fetch=None):
    if any(m['provider'].casefold()!='deepseek' or m['model']!='deepseek-flash' for m in config['models'].values()):
        raise ValueError('exhaustive_live_preflight_supports_configured_deepseek_flash_only')
    secret=os.environ.get('DEEPSEEK_API_KEY')
    if not secret:raise ValueError('DEEPSEEK_CREDENTIAL_MISSING_BEFORE_ANY_RESERVATION')
    def live_fetch(url,headers):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=30) as response:return response.read()
        except urllib.error.HTTPError as error:raise ValueError('provider_preflight_http_status:'+str(error.code)) from None
    fetch=fetch or live_fetch
    raw_models=fetch(MODELS_URL,{'Authorization':'Bearer '+secret})
    models=json.loads(raw_models)
    available={m['id']:m for m in models.get('data',[])}
    if 'deepseek-flash' not in available:raise ValueError('configured_provider_model_unavailable')
    limits=available['deepseek-flash']
    for m in config['models'].values():
        if limits.get('context_window') and m['max_input_tokens']+m['max_output_tokens']>limits['context_window']:
            raise ValueError('configured_tokens_exceed_current_provider_context')
        if limits.get('max_output_tokens') and m['max_output_tokens']>limits['max_output_tokens']:
            raise ValueError('configured_output_exceeds_current_provider_model')
    raw_price=fetch(PRICING_URL,{})
    prices=flash_prices(raw_price)
    for model in config['models'].values():
        if prices['input']>Decimal(model['input_usd_per_million']) or prices['output']>Decimal(model['output_usd_per_million']):
            raise ValueError('current_provider_price_exceeds_approved_ceiling')
    result={'checked_at':datetime.now(timezone.utc).isoformat(),'credential_validated':True,'model':'deepseek-flash',
        'provider_model_metadata':limits,'pricing_url':PRICING_URL,'pricing_page_sha256':hashlib.sha256(raw_price).hexdigest(),
        'input_peak_cache_miss_usd_per_million':str(prices['input']),'output_peak_usd_per_million':str(prices['output']),
        'model_version':prices['model_version'],'model_sends':0,'model_reservations':0,'credential_value_recorded':False}
    atomic(directory/'provider_preflight.json',result)
    return result
