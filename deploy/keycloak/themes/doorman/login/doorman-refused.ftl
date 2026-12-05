<#--
  require-app-member's refusal: the account is not a member of the app. Its one button posts back to the step, which
  ends the Keycloak session and starts this sign-in again, so someone signed in elsewhere can switch accounts.
  Adapted from Keycloak's base/login/error.ftl (https://github.com/keycloak/keycloak), licensed under the Apache
  License 2.0 (LICENSES/Apache-2.0.txt at the repository root); changed by doorman.
-->
<#import "template.ftl" as layout>
<@layout.registrationLayout displayMessage=false; section>
    <#if section = "header">
        ${msg("errorTitle")}
    <#elseif section = "form">
        <div id="kc-error-message">
            <p class="instruction">${message.summary}</p>
        </div>
        <form id="doorman-another-account" action="${url.loginAction}" method="post">
            <input type="hidden" name="another-account" value="yes">
            <button type="submit" id="doorman-another-account-button" class="pf-v5-c-button pf-m-link pf-m-inline">Sign in with another account</button>
        </form>
    </#if>
</@layout.registrationLayout>
