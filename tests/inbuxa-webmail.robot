*** Settings ***
Library    SSHLibrary
Library    Collections
Suite Teardown    Remove Discovery Fixture

*** Variables ***
${HOST}            webmail.ns8-ci.test
${FIXTURE}         module/traefik1/srv/http/jmap
${DISCOVERED}      https://discovered.example.test
${MANUAL}          https://manual.example.test

*** Keywords ***
Run On Node
    [Arguments]    ${command}
    ${output}    ${stderr}    ${rc} =    Execute Command
    ...    ${command}    return_stderr=True    return_rc=True
    Should Be Equal As Integers    ${rc}    0    ${output}${stderr}
    RETURN    ${output}

Read Action
    [Arguments]    ${action}
    ${output} =    Run On Node    api-cli run module/${module_id}/${action}
    ${parsed} =    Evaluate    json.loads($output)    modules=json
    RETURN    ${parsed}

Remove Discovery Fixture
    Execute Command    redis-cli DEL ${FIXTURE}

Provider Is Discoverable
    [Arguments]    ${uuid}
    ${defaults} =    Read Action    get-defaults
    FOR    ${provider}    IN    @{defaults}[mail_servers]
        IF    $provider["module_uuid"] == $uuid    RETURN
    END
    Fail    Provider ${uuid} not found in get-defaults

Provider Is Effective
    [Arguments]    ${url}
    ${config} =    Read Action    get-configuration
    Should Be Equal    ${config}[effective_mail_server_url]    ${url}

Webmail Is Healthy
    ${port} =    Run On Node    runagent -m ${module_id} printenv TCP_PORT
    Run On Node    curl -fsS --max-time 5 http://127.0.0.1:${port}/api/health
    Run On Node    curl -kfsS --max-time 5 --resolve ${HOST}:443:127.0.0.1 https://${HOST}/api/health

Webmail Secrets Stay Private
    ${config} =    Read Action    get-configuration
    Should Be True    ${config}[has_app_secret]
    Should Be True    ${config}[has_oauth_client_secret]
    Dictionary Should Not Contain Key    ${config}    app_secret
    Dictionary Should Not Contain Key    ${config}    oauth_client_secret
    ${mode} =    Run On Node    runagent -m ${module_id} stat -c %a webmail-secrets.env
    Should Be Equal    ${mode}    600
    Run On Node    runagent -m ${module_id} python3 -c 'import agent, os, webmail_config as c; values = c.load_secrets().values(); redis = agent.redis_connect(use_replica=True); env = redis.hgetall("module/" + os.environ["MODULE_ID"] + "/environment"); assert not any(secret in value for value in env.values() for secret in values)'

*** Test Cases ***
Install Webmail
    ${output} =    Run On Node    add-module ${IMAGE_URL} 1
    # add-module prints a Python mapping; api-cli run prints JSON.
    ${installed} =    Evaluate    ast.literal_eval($output)    modules=ast
    Set Suite Variable    ${module_id}    ${installed}[module_id]
    ${config} =    Read Action    get-configuration
    Should Not Be True    ${config}[configured]
    Webmail Secrets Stay Private

Select A Discovered JMAP Provider
    # Use an existing module UUID with a synthetic JMAP record. This does
    # not require the Inbuxa Server module or exercise an OAuth exchange.
    ${uuid} =    Run On Node    redis-cli HGET cluster/module_uuid traefik1
    Should Not Be Empty    ${uuid}
    Run On Node    redis-cli HSET ${FIXTURE} url ${DISCOVERED} domain discovered.example.test
    Wait Until Keyword Succeeds    1 min    3 sec    Provider Is Discoverable    ${uuid}
    Run On Node    api-cli run module/${module_id}/configure-module --data '{"host":"${HOST}","server_mode":"discovered","mail_server":"${uuid}"}'
    Provider Is Effective    ${DISCOVERED}
    Wait Until Keyword Succeeds    2 min    5 sec    Webmail Is Healthy
    Run On Node    redis-cli HSET ${FIXTURE} url https://moved.example.test
    Run On Node    redis-cli PUBLISH module/traefik1/event/jmap-changed '{}'
    Wait Until Keyword Succeeds    1 min    3 sec    Provider Is Effective    https://moved.example.test
    Remove Discovery Fixture

Configure Manual Mail Routing
    Run On Node    api-cli run module/${module_id}/configure-module --data '{"host":"${HOST}","server_mode":"manual","mail_server_url":"${MANUAL}","mail_servers":[{"domain":" Mapped.Example.Test. ","url":"https://routed.example.test/"}]}'
    Wait Until Keyword Succeeds    2 min    5 sec    Webmail Is Healthy
    ${config} =    Read Action    get-configuration
    Should Be Equal    ${config}[effective_mail_server_url]    ${MANUAL}
    Should Be Equal    ${config}[mail_servers][0][domain]    mapped.example.test
    ${mode} =    Run On Node    runagent -m ${module_id} stat -c %a webmail-config/mail-servers.json
    Should Be Equal    ${mode}    600
    Webmail Secrets Stay Private

Provision A Secret Through Standard Input
    ${before} =    Run On Node    runagent -m ${module_id} sha256sum webmail-secrets.env
    Run On Node    set -o pipefail; openssl rand -hex 48 | runagent -m ${module_id} set-webmail-oauth-secret
    ${after} =    Run On Node    runagent -m ${module_id} sha256sum webmail-secrets.env
    Should Not Be Equal    ${after}    ${before}
    Webmail Secrets Stay Private
    Wait Until Keyword Succeeds    2 min    5 sec    Webmail Is Healthy

Back Up And Restore Webmail
    ${output} =    Run On Node    api-cli run cluster/list-cluster-backup-endpoints
    ${url} =    Evaluate    json.loads($output)["endpoints"][0]["url"]    modules=json
    ${output} =    Run On Node    api-cli run cluster/add-backup-repository --data '{"name":"webmail-test","provider":"cluster","url":"${url}","password":"","parameters":{}}'
    ${repository} =    Evaluate    json.loads($output)["id"]    modules=json
    ${backup} =    Run On Node    api-cli run cluster/add-backup --data '{"name":"webmail-test","repository":"${repository}","schedule":"daily","retention":1,"instances":["${module_id}"],"enabled":true}'
    ${fingerprint} =    Run On Node    runagent -m ${module_id} sha256sum webmail-secrets.env
    Run On Node    api-cli run cluster/run-backup --data '{"id":${backup}}'
    ${uuid} =    Run On Node    runagent -m ${module_id} printenv MODULE_UUID
    ${output} =    Run On Node    api-cli run cluster/restore-module --data '{"repository":"${repository}","path":"inbuxa-webmail/${uuid}","snapshot":"","node":1,"replace":true}'
    ${restored} =    Evaluate    json.loads($output)    modules=json
    Set Suite Variable    ${module_id}    ${restored}[module_id]
    Wait Until Keyword Succeeds    2 min    5 sec    Webmail Is Healthy
    ${config} =    Read Action    get-configuration
    Should Be Equal    ${config}[effective_mail_server_url]    ${MANUAL}
    ${restored_fingerprint} =    Run On Node    runagent -m ${module_id} sha256sum webmail-secrets.env
    Should Be Equal    ${restored_fingerprint}    ${fingerprint}
    Webmail Secrets Stay Private

Remove Webmail
    Run On Node    remove-module --no-preserve ${module_id}
