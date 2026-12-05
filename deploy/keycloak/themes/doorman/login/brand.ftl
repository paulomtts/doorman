<#--
  An app's branding, read from its client's attributes, which only doorman writes (doorman.brand.title, .logo,
  .accent, .welcome). doorman validates every value on the way in; this file checks again and ignores whatever does
  not pass, so a bad value only loses the branding. Its length caps are twice doorman's, so it only drops what doorman
  would never have stored. Everything stays under FreeMarker's HTML auto-escaping: nothing here uses ?no_esc.
-->
<#function value key>
    <#if client?? && client.attributes??>
        <#return (client.attributes[key])!"">
    </#if>
    <#return "">
</#function>

<#function accent>
    <#local v = value("doorman.brand.accent")>
    <#return v?matches("#[0-9a-fA-F]{6}")?then(v, "")>
</#function>

<#function logo>
    <#local v = value("doorman.brand.logo")>
    <#return (v?length lte 98400 && v?matches("data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/]+={0,2}"))?then(v, "")>
</#function>

<#function text key most>
    <#local v = value(key)>
    <#return (v?length lte most && v == v?trim && !v?matches(".*[\\p{Cc}\\p{Cf}\\p{Zl}\\p{Zp}].*", "s"))?then(v, "")>
</#function>

<#function appTitle>
    <#return text("doorman.brand.title", 120)>
</#function>

<#function branded>
    <#return logo()?has_content || appTitle()?has_content>
</#function>

<#macro pageTitle original>${original}<#if appTitle()?has_content> · ${appTitle()}</#if></#macro>

<#macro style>
    <#if accent()?has_content>
    <style>
        :root {
            --pf-v5-global--primary-color--100: ${accent()};
            --pf-v5-global--primary-color--200: ${accent()};
            --pf-v5-global--link--Color: ${accent()};
            --pf-v5-global--link--Color--hover: ${accent()};
            --pf-v5-c-button--m-primary--BackgroundColor: ${accent()};
            --pf-v5-c-button--m-primary--hover--BackgroundColor: ${accent()};
            --pf-v5-c-button--m-primary--focus--BackgroundColor: ${accent()};
            --pf-v5-c-button--m-primary--active--BackgroundColor: ${accent()};
            --keycloak-card-top-color: ${accent()};
        }
    </style>
    </#if>
</#macro>

<#macro header>
    <#if branded()>
        <span class="doorman-brand" style="display:inline-flex;align-items:center;gap:12px">
            <#if logo()?has_content><img src="${logo()}" alt="" style="max-height:48px;max-width:160px"></#if>
            <span>${appTitle()}</span>
        </span>
        <div class="doorman-by" style="font-size:12px;letter-spacing:normal;text-transform:none;opacity:.75;margin-top:4px">Sign-in by doorman</div>
    <#else>
        <#nested>
    </#if>
</#macro>

<#macro welcome>
    <#local w = text("doorman.brand.welcome", 400)>
    <#if w?has_content && (pageId!"") == "login">
        <p id="doorman-welcome" class="pf-v5-u-mb-md">${w}</p>
    </#if>
</#macro>
