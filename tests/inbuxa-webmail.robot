*** Settings ***
Library    SSHLibrary
Library    Collections
Suite Teardown    Remove Discovery Fixture

*** Variables ***
${HOST}            webmail.ns8-ci.test
${SERVER_ID}       inbuxa1
${SERVER_UUID}     2ad0eca3-bafa-4f89-ac17-b02b28a89ac1
${SERVER_DOMAIN}   mail.example.test
${FIXTURE}         module/${SERVER_ID}/srv/http/jmap
${FIXTURE_OWNED}   ${FALSE}
${DISCOVERED}      https://discovered.example.test
${ADMIN}           https://admin.example.test
${MANUAL}          https://manual.example.test
${BASELINE}        ghcr.io/geniusdynamics/inbuxa-webmail:1.0.0-testing.1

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
    IF    $FIXTURE_OWNED
        Run On Node    redis-cli DEL ${FIXTURE}
        Run On Node    redis-cli HDEL cluster/module_uuid ${SERVER_ID}
        Run On Node    redis-cli HDEL cluster/module_node ${SERVER_ID}
        Set Suite Variable    ${FIXTURE_OWNED}    ${FALSE}
    END

Provider Is Discoverable
    [Arguments]    ${uuid}
    ${defaults} =    Read Action    get-defaults
    FOR    ${provider}    IN    @{defaults}[mail_servers]
        IF    $provider["module_uuid"] == $uuid
            Should Be Equal    ${provider}[label]    ${SERVER_ID}
            Should Be Equal    ${provider}[domain]    ${SERVER_DOMAIN}
            Should Be Equal    ${provider}[url]    ${DISCOVERED}
            Should Be Equal    ${provider}[adminUrl]    ${ADMIN}
            RETURN
        END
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
    Should Be Equal    ${config}[session_backend]    memory
    Webmail Secrets Stay Private

Select A Discovered JMAP Provider
    # Mirror the production inbuxa image's first instance and JMAP record.
    # Provide no agent or reader role; discovery must use only public fields.
    ${existing} =    Run On Node    redis-cli EXISTS ${FIXTURE}
    Should Be Equal    ${existing}    0
    ${existing} =    Run On Node    redis-cli HEXISTS cluster/module_node ${SERVER_ID}
    Should Be Equal    ${existing}    0
    ${reserved} =    Run On Node    redis-cli HSETNX cluster/module_uuid ${SERVER_ID} ${SERVER_UUID}
    Should Be Equal    ${reserved}    1
    Set Suite Variable    ${FIXTURE_OWNED}    ${TRUE}
    Run On Node    redis-cli HSET cluster/module_node ${SERVER_ID} 1
    ${record} =    Catenate
    ...    module_id ${SERVER_ID} module_uuid ${SERVER_UUID} node 1 mail_hostname smtp.example.test
    ...    mail_domain ${SERVER_DOMAIN} url ${DISCOVERED} host discovered.example.test
    ...    port 443 oauth_client_id ihasmail-inbuxa admin_url ${ADMIN}
    Run On Node    redis-cli HSET ${FIXTURE} ${record}
    ${authorizations} =    Run On Node    redis-cli SMEMBERS cluster/authorizations/module/${module_id}
    Should Not Contain    ${authorizations}    :reader
    ${grant} =    Run On Node    redis-cli HEXISTS roles/module/${module_id} module/${SERVER_ID}
    Should Be Equal    ${grant}    0
    Wait Until Keyword Succeeds    1 min    3 sec    Provider Is Discoverable    ${SERVER_UUID}
    Run On Node    api-cli run module/${module_id}/configure-module --data '{"host":"${HOST}","server_mode":"discovered","mail_server":"${SERVER_UUID}"}'
    Provider Is Effective    ${DISCOVERED}
    ${routes} =    Run On Node    runagent -m ${module_id} cat webmail-config/mail-servers.json
    ${route} =    Evaluate    json.loads($routes)[$SERVER_DOMAIN]    modules=json
    Should Be Equal    ${route}[url]    ${DISCOVERED}
    Should Be Equal    ${route}[adminUrl]    ${ADMIN}
    Wait Until Keyword Succeeds    2 min    5 sec    Webmail Is Healthy
    Run On Node    redis-cli HSET ${FIXTURE} url https://moved.example.test host moved.example.test
    Run On Node    redis-cli PUBLISH module/${SERVER_ID}/event/jmap-changed '{"module_id":"${SERVER_ID}","module_uuid":"${SERVER_UUID}"}'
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

Upgrade From Testing Release
    ${output} =    Run On Node    add-module ${BASELINE} 1
    ${installed} =    Evaluate    ast.literal_eval($output)    modules=ast
    Set Suite Variable    ${module_id}    ${installed}[module_id]
    TRY
        Run On Node    api-cli run module/${module_id}/configure-module --data '{"host":"${HOST}","server_mode":"manual","mail_server_url":"${MANUAL}"}'
        Wait Until Keyword Succeeds    2 min    5 sec    Webmail Is Healthy
        ${before} =    Run On Node    runagent -m ${module_id} sha256sum webmail-secrets.env
        Run On Node    api-cli run cluster/update-module --data '{"module_url":"${IMAGE_URL}","instances":["${module_id}"],"force":true}'
        Wait Until Keyword Succeeds    2 min    5 sec    Webmail Is Healthy
        ${config} =    Read Action    get-configuration
        Should Be Equal    ${config}[session_backend]    memory
        Should Be Equal    ${config}[effective_mail_server_url]    ${MANUAL}
        ${after} =    Run On Node    runagent -m ${module_id} sha256sum webmail-secrets.env
        Should Be Equal    ${after}    ${before}
        ${port} =    Run On Node    runagent -m ${module_id} printenv TCP_PORT
        ${health} =    Run On Node    curl -fsS --max-time 5 http://127.0.0.1:${port}/api/health
        Should Contain    ${health}    27.1-rc.21
        Run On Node    api-cli run module/${module_id}/configure-module --data '{"session_backend":"cookie","public_host":"shared.example.test"}'
        Wait Until Keyword Succeeds    2 min    5 sec    Webmail Is Healthy
        ${config} =    Read Action    get-configuration
        Should Be Equal    ${config}[public_url]    https://shared.example.test
        ${env} =    Run On Node    runagent -m ${module_id} cat webmail.env
        Should Contain    ${env}    SESSION_BACKEND=cookie
        Should Contain    ${env}    PUSH_MODE=relay
        Should Contain    ${env}    SECURE_COOKIES=1
    FINALLY
        Run On Node    remove-module --no-preserve ${module_id}
    END
