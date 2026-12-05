package doorman;

import jakarta.ws.rs.core.Response;
import java.util.List;
import java.util.Map;
import org.keycloak.Config;
import org.keycloak.authentication.AuthenticationFlowContext;
import org.keycloak.authentication.Authenticator;
import org.keycloak.authentication.AuthenticatorFactory;
import org.keycloak.events.Errors;
import org.keycloak.models.AuthenticationExecutionModel.Requirement;
import org.keycloak.models.AuthenticatorConfigModel;
import org.keycloak.models.ClientModel;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.KeycloakSessionFactory;
import org.keycloak.models.RealmModel;
import org.keycloak.models.RoleModel;
import org.keycloak.models.UserModel;
import org.keycloak.provider.ProviderConfigProperty;
import org.keycloak.services.managers.AuthenticationManager;

/**
 * Lets the flow go on only for a person who holds the "member" role of the client being signed in to, directly or
 * through a group. A client without that role is refused too, unless this step's configuration says to let such
 * clients through (the realm's reset-credentials flow, which the account console and Grafana also use).
 *
 * A refusal is a challenge, not a failure: a failure counts towards brute-force lock-out, which would lock the person
 * out of every app. Answering the refusal page checks again, so it is shown again. Nothing here ever lets a person
 * through by default: no configuration, no user or no client all refuse.
 *
 * The refusal page offers "Sign in with another account": that answer ends the person's Keycloak session, if they came
 * with one, and starts this sign-in again from its first step with nobody signed in, so the same request of the app
 * goes on with whoever signs in next. Every account still passes this step before any code is issued.
 *
 * Compare with Keycloak's Authenticator SPI at every Keycloak upgrade.
 */
public class RequireAppMember implements Authenticator, AuthenticatorFactory {
    public static final String ID = "require-app-member";
    public static final String ROLE = "member";
    public static final String WITHOUT_ROLE = "clients-without-member-role";
    public static final String REFUSE = "refuse";
    public static final String ALLOW = "allow";
    public static final String REFUSAL = "This account is not a member of this app. Ask the people who run the app to invite you.";
    public static final String PAGE = "doorman-refused.ftl";
    public static final String ANOTHER = "another-account";

    @Override
    public void authenticate(AuthenticationFlowContext context) {
        ClientModel client = context.getAuthenticationSession() == null ? null : context.getAuthenticationSession().getClient();
        UserModel user = context.getUser();
        if (client != null && user != null && admitted(context, client, user)) {
            context.success();
            return;
        }
        context.getEvent().user(user).error(Errors.ACCESS_DENIED);
        Response page = context.form().setError(REFUSAL).createForm(PAGE);
        context.challenge(Response.fromResponse(page).status(Response.Status.FORBIDDEN).build());
    }

    private boolean admitted(AuthenticationFlowContext context, ClientModel client, UserModel user) {
        RoleModel member = client.getRole(ROLE);
        if (member == null) {
            return ALLOW.equals(setting(context.getAuthenticatorConfig()));
        }
        return user.isEnabled() && user.hasRole(member);
    }

    private String setting(AuthenticatorConfigModel config) {
        if (config == null) {
            return REFUSE;
        }
        Map<String, String> values = config.getConfig();
        return values == null ? REFUSE : values.getOrDefault(WITHOUT_ROLE, REFUSE);
    }

    @Override
    public void action(AuthenticationFlowContext context) {
        if (context.getHttpRequest().getDecodedFormParameters().containsKey(ANOTHER)) {
            signOut(context);
            context.resetFlow();
            return;
        }
        authenticate(context);
    }

    private void signOut(AuthenticationFlowContext context) {
        KeycloakSession session = context.getSession();
        AuthenticationManager.AuthResult signedIn = AuthenticationManager.authenticateIdentityCookie(session, context.getRealm(), true);
        if (signedIn != null) {
            AuthenticationManager.backchannelLogout(session, context.getRealm(), signedIn.session(), context.getUriInfo(),
                context.getConnection(), context.getHttpRequest().getHttpHeaders(), true);
        }
        AuthenticationManager.expireIdentityCookie(session);
    }

    @Override public boolean requiresUser() { return true; }
    @Override public boolean configuredFor(KeycloakSession session, RealmModel realm, UserModel user) { return true; }
    @Override public void setRequiredActions(KeycloakSession session, RealmModel realm, UserModel user) { }
    @Override public void close() { }

    @Override public Authenticator create(KeycloakSession session) { return this; }
    @Override public void init(Config.Scope config) { }
    @Override public void postInit(KeycloakSessionFactory factory) { }
    @Override public String getId() { return ID; }
    @Override public String getDisplayType() { return "Require app member"; }
    @Override public String getReferenceCategory() { return null; }
    @Override public boolean isConfigurable() { return true; }
    @Override public Requirement[] getRequirementChoices() { return new Requirement[] {Requirement.REQUIRED}; }
    @Override public boolean isUserSetupAllowed() { return false; }
    @Override public String getHelpText() { return "Refuses a person who lacks the member role of the client they sign in to."; }

    @Override
    public List<ProviderConfigProperty> getConfigProperties() {
        ProviderConfigProperty property = new ProviderConfigProperty(
            WITHOUT_ROLE,
            "Clients without a member role",
            "refuse: nobody signs in to such a client through this step. allow: anyone does (for flows shared with clients that are not apps).",
            ProviderConfigProperty.LIST_TYPE,
            REFUSE
        );
        property.setOptions(List.of(REFUSE, ALLOW));
        return List.of(property);
    }
}
