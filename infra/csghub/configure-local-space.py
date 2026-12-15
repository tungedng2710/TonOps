"""Configure the local Space and compatibility fixes for the bundled portal."""
import json
import re
from pathlib import Path

template = Path("/opt/csghub/embedded/etc/nginx/nginx.conf.sample")
marker = "        # Default route\n"
original = template.read_text()
assert original.count(marker) == 1
runtimes = {
    "tungn197/yolo-object-detection": "yolo-space",
    "tungn197/latex-ocr": "latex-space",
}
location = ""
for repo, service in runtimes.items():
    variable = service.replace("-", "_") + "_runtime"
    location += f"""        location ^~ /local-spaces/{repo}/ {{
            resolver 127.0.0.11 valid=10s ipv6=off;
            set ${variable} http://{service}:8080;
            rewrite ^/local-spaces/{re.escape(repo)}(/.*)$ $1 break;
            proxy_pass ${variable};
            proxy_set_header Host $http_host;
            proxy_set_header X-Forwarded-Proto $scheme;
            client_max_body_size 10m;
        }}

"""
template.write_text(original.replace(marker, location + marker, 1))

asset = Path("/opt/csghub/overrides/components-Dvcc0ScX.js")
source = asset.read_bytes()
jwt_url = b'return`${t.appEndpoint}?jwt=${e}`'
same_origin_url = b'return t.appEndpoint?.startsWith("/local-spaces/")?t.appEndpoint:`${t.appEndpoint}?jwt=${e}`'
assert source.count(jwt_url) == 1
endpoint_url = b'k=x((()=>"true"===ENABLE_HTTPS?`https://${p.endpoint}`:`http://${p.endpoint}`))'
local_endpoint_url = b'k=x((()=>p.endpoint?.startsWith("/local-spaces/")?p.endpoint:"true"===ENABLE_HTTPS?`https://${p.endpoint}`:`http://${p.endpoint}`))'
assert source.count(endpoint_url) == 1
legacy_permissions = b"s.value=e.can_manage,i.value=e.can_write"
normalized_permissions = b"s.value=(e.can_manage??e.can_admin??false),i.value=e.can_write"
assert source.count(legacy_permissions) == 1
prompt_detail = b"k.value=a.value.data.detail,U(k.value),R(),!0"
prompt_permissions = b"k.value=a.value.data.detail,k.value.can_manage??=k.value.can_admin,U(k.value),R(),!0"
assert source.count(prompt_detail) == 1
prompt_status = (
    b'o("span",vK,"["+s(a.isPrivate?g(t)("all.private"):g(t)("all.public"))'
)
prompt_status_caption = (
    b'a.isPrivate?g(t)("prompts.listSettings.privateVis"):g(t)("prompts.listSettings.publicVis")'
)
prompt_update = b'ht(l,n).put().json();s.value?De({message:s.value.msg,type:"warning"}):De({message:t("all.updateSuccess"),type:"success"})},U=async()=>{const e=`/prompts/'
prompt_update_visibility = b'ht(l,n).put().json();s.value?(b.value=a.promptsDetails.private?"Private":"Public",De({message:s.value.msg,type:"warning"})):(typeof e.private==="boolean"&&(a.promptsDetails.private=e.private),De({message:t("all.updateSuccess"),type:"success"}))},U=async()=>{const e=`/prompts/'
assert source.count(prompt_status_caption) == 1
assert source.count(prompt_update) == 1
assert source.count(prompt_status) == 1
asset_notice = (
    b'if(["create","delete","add"].includes(a))return{'
    b'title:this.$t(`notification.asset.${a}Title`,{type:l,path:t}),'
    b'content:this.$t(`notification.asset.${a}Content`,{type:l,path:t})}'
)
asset_notice_fallback = (
    b'if(["create","delete","add"].includes(a)){'
    b'const titleKey=`notification.asset.${a}Title`,contentKey=`notification.asset.${a}Content`;'
    b'const title=this.$t(titleKey,{type:l,path:t}),content=this.$t(contentKey,{type:l,path:t});'
    b'const action={create:"Created",delete:"Deleted",add:"Added"}[a];'
    b'return{title:title===titleKey?"Repository "+action.toLowerCase():title,'
    b'content:content===contentKey?`${action} ${t||"the repository"}.`:content}}'
)
assert source.count(asset_notice) == 1
resource_fields = b"resource_id:N.value.cloud_resource,cluster_id:N.value.space_cluster"
resource_fields_default = b'resource_id:N.value.cloud_resource||0,cluster_id:N.value.space_cluster||""'
fetch_resources = b"M.value=t.data,F()"
fetch_resources_when_available = b"M.value=t.data||[],N.value.space_cluster&&F()"
creation_description = b'o("p",tB,s(a.$t("application_spaces.new.subTitle2")),1)'
creation_description_with_hint = (
    creation_description +
    b',M.value.length?c("",!0):o("p",tB,"No compute cluster is registered. You can create the Space repository now and connect a runtime later.")'
)
assert source.count(resource_fields) == 1
assert source.count(fetch_resources) == 1
assert source.count(creation_description) == 1
asset.write_bytes(
    source.replace(jwt_url, same_origin_url, 1)
    .replace(endpoint_url, local_endpoint_url, 1)
    .replace(legacy_permissions, normalized_permissions, 1)
    .replace(prompt_detail, prompt_permissions, 1)
    .replace(prompt_status, prompt_status.replace(b"a.isPrivate?", b"e.promptsDetails.private?"), 1)
    .replace(prompt_status_caption, prompt_status_caption.replace(b"a.isPrivate?", b"e.promptsDetails.private?"), 1)
    .replace(prompt_update, prompt_update_visibility, 1)
    .replace(asset_notice, asset_notice_fallback, 1)
    .replace(resource_fields, resource_fields_default, 1)
    .replace(fetch_resources, fetch_resources_when_available, 1)
    .replace(creation_description, creation_description_with_hint, 1)

)

# Omnibus starts services with their own environment instead of the container's.
run_template = Path("/opt/csghub/embedded/sv/server/templates/run.sample")
run_script = run_template.read_text()
server_marker = "readonly ENV_DIR=/opt/csghub/service/server/env\n"
assert run_script.count(server_marker) == 1
health_urls = {repo: f"http://{service}:8080/health" for repo, service in runtimes.items()}
runtime_settings = f"export CSGHUB_ALLOW_REPOSITORY_ONLY_SPACES=1\nexport CSGHUB_LOCAL_SPACE_RUNTIMES='{json.dumps(health_urls)}'\n"
run_template.write_text(run_script.replace(server_marker, server_marker + runtime_settings, 1))
