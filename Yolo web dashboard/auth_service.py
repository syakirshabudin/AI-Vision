import os
import ssl
import ldap3
from ldap3 import Server, Connection, ALL, NTLM, Tls

LDAP_SERVER = os.getenv('LDAP_SERVER', "MYPENC7DC02.corp.JABIL.ORG")
LDAP_DOMAIN = os.getenv('LDAP_DOMAIN', "corp.JABIL.ORG")

def verify_ldap_credentials(username, password):
    """
    Authenticates user credentials against the corporate Active Directory / LDAP server
    with multiple fallback protocols (Windows Network Logon, LDAPS port 636, LDAP port 389).
    """
    if not username or not password:
        return False, "NTID and Password are required.", None

    user_clean = username.strip()
    if '\\' in user_clean:
        user_clean = user_clean.split('\\')[-1].strip()
    if '@' in user_clean:
        user_clean = user_clean.split('@')[0].strip()

    authenticated = False
    auth_method = ""
    active_conn = None

    # Method 1: Native Windows Domain Authentication (win32security LogonUser)
    try:
        import win32security
        for domain in ["corp.JABIL.ORG", "CORP", "JABIL", ""]:
            try:
                handle = win32security.LogonUser(
                    user_clean,
                    domain,
                    password,
                    win32security.LOGON32_LOGON_NETWORK,
                    win32security.LOGON32_PROVIDER_DEFAULT
                )
                if handle:
                    authenticated = True
                    auth_method = f"Windows Domain ({domain or 'Default'})"
                    handle.Close()
                    break
            except Exception as e_w:
                pass
    except ImportError:
        pass

    # Method 2: LDAP3 Protocol Attempts
    if not authenticated:
        # Candidate UPNs and bind usernames
        candidates = [
            (f"{user_clean}@{LDAP_DOMAIN}", 'SIMPLE'),
            (f"{user_clean}@jabil.com", 'SIMPLE'),
            (f"corp\\{user_clean}", 'NTLM'),
            (f"CORP\\{user_clean}", 'NTLM'),
            (f"JABIL\\{user_clean}", 'NTLM'),
            (user_clean, 'SIMPLE')
        ]

        tls_conf = Tls(validate=ssl.CERT_NONE)

        # Try Port 636 (LDAPS) then Port 389 (LDAP)
        server_configs = [
            {'port': 636, 'use_ssl': True, 'tls': tls_conf},
            {'port': 389, 'use_ssl': False, 'tls': None}
        ]

        for sc in server_configs:
            if authenticated:
                break
            try:
                server = Server(
                    LDAP_SERVER,
                    port=sc['port'],
                    use_ssl=sc['use_ssl'],
                    tls=sc['tls'],
                    get_info=ALL,
                    connect_timeout=4
                )
                for bind_user, auth_type in candidates:
                    try:
                        if auth_type == 'NTLM':
                            conn = Connection(server, user=bind_user, password=password, authentication=NTLM, auto_bind=False)
                        else:
                            conn = Connection(server, user=bind_user, password=password, auto_bind=False)
                        
                        if conn.bind():
                            authenticated = True
                            auth_method = f"LDAP (Port {sc['port']} - {auth_type} as {bind_user})"
                            active_conn = conn
                            break
                        else:
                            conn.unbind()
                    except Exception as e_bind:
                        continue
            except Exception as e_srv:
                continue

    if not authenticated:
        print(f"[AUTH FAILED]: NTID '{user_clean}' failed authentication on {LDAP_SERVER}")
        return False, "Invalid NTID or Password.", None

    print(f"[AUTH SUCCESS]: NTID '{user_clean}' authenticated via {auth_method}")

    # Query Active Directory details
    display_name = user_clean
    first_name = user_clean
    email = f"{user_clean}@jabil.com"

    # If we have an active LDAP connection or can create one to fetch AD details
    conn_to_query = active_conn
    close_after = False

    if not conn_to_query:
        try:
            tls_conf = Tls(validate=ssl.CERT_NONE)
            server = Server(LDAP_SERVER, port=636, use_ssl=True, tls=tls_conf, connect_timeout=3)
            conn_to_query = Connection(server, user=f"{user_clean}@{LDAP_DOMAIN}", password=password, auto_bind=True)
            close_after = True
        except Exception:
            try:
                server = Server(LDAP_SERVER, port=389, use_ssl=False, connect_timeout=3)
                conn_to_query = Connection(server, user=f"corp\\{user_clean}", password=password, authentication=NTLM, auto_bind=True)
                close_after = True
            except Exception:
                conn_to_query = None

    if conn_to_query:
        try:
            search_base = "DC=corp,DC=JABIL,DC=ORG"
            search_filter = f"(sAMAccountName={user_clean})"
            conn_to_query.search(search_base, search_filter, attributes=['displayName', 'givenName', 'sn', 'mail'])
            if conn_to_query.entries:
                entry = conn_to_query.entries[0]
                if hasattr(entry, 'displayName') and entry.displayName and str(entry.displayName).strip():
                    display_name = str(entry.displayName).strip()
                if hasattr(entry, 'givenName') and entry.givenName and str(entry.givenName).strip():
                    first_name = str(entry.givenName).strip()
                elif display_name:
                    first_name = display_name.split(' ')[0].replace(',', '')
                if hasattr(entry, 'mail') and entry.mail and str(entry.mail).strip():
                    email = str(entry.mail).strip()
        except Exception as e_attr:
            print(f"[LDAP Attributes Warning]: {e_attr}")
        finally:
            if close_after:
                try:
                    conn_to_query.unbind()
                except Exception:
                    pass

    # If first_name still looks like an ID, format it nicely
    if first_name == user_clean and display_name != user_clean:
        first_name = display_name.split(' ')[0].replace(',', '')

    user_info = {
        'username': user_clean,
        'display_name': display_name,
        'first_name': first_name,
        'email': email,
        'authenticated': True
    }
    return True, "Login successful", user_info
