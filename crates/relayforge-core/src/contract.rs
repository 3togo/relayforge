use serde_json::{json, Value};

pub const BUS_NAME: &str = "io.github.erhanzeyrek.WifiHotspot";
pub const OBJECT_PATH: &str = "/io/github/erhanzeyrek/WifiHotspot";
pub const INTERFACE_NAME: &str = BUS_NAME;
pub const CONTROL_ACTION: &str = "io.github.erhanzeyrek.WifiHotspot.control";
pub const MANAGE_ACTION: &str = "io.github.erhanzeyrek.WifiHotspot.manage";
pub const MAX_MESSAGE: usize = 1024 * 1024;
pub const CONTRACT_JSON: &str = include_str!("../dbus-contract.json");

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Method {
    Start,
    Stop,
    GetStatus,
    GetClients,
    GetConfig,
    SetConfig,
    GetInterfaces,
    GetCapabilities,
    SwitchBandAndReconnect,
    PrepareFirewall,
}

impl Method {
    pub const ALL: [Self; 10] = [
        Self::Start,
        Self::Stop,
        Self::GetStatus,
        Self::GetClients,
        Self::GetConfig,
        Self::SetConfig,
        Self::GetInterfaces,
        Self::GetCapabilities,
        Self::SwitchBandAndReconnect,
        Self::PrepareFirewall,
    ];

    pub fn action(self) -> Option<&'static str> {
        match self {
            Self::GetConfig | Self::SetConfig => Some(MANAGE_ACTION),
            Self::Start | Self::Stop => Some(CONTROL_ACTION),
            Self::SwitchBandAndReconnect | Self::PrepareFirewall => Some(MANAGE_ACTION),
            Self::GetStatus | Self::GetClients | Self::GetInterfaces | Self::GetCapabilities => {
                None
            }
        }
    }

    pub fn protected(self) -> bool {
        self.action().is_some()
    }

    pub fn name(self) -> &'static str {
        match self {
            Self::Start => "Start",
            Self::Stop => "Stop",
            Self::GetStatus => "GetStatus",
            Self::GetClients => "GetClients",
            Self::GetConfig => "GetConfig",
            Self::SetConfig => "SetConfig",
            Self::GetInterfaces => "GetInterfaces",
            Self::GetCapabilities => "GetCapabilities",
            Self::SwitchBandAndReconnect => "SwitchBandAndReconnect",
            Self::PrepareFirewall => "PrepareFirewall",
        }
    }

    pub fn input_signature(self) -> &'static str {
        match self {
            Self::SetConfig | Self::SwitchBandAndReconnect => "s",
            _ => "",
        }
    }

    pub fn output_signature(self) -> &'static str {
        match self {
            Self::Stop | Self::SetConfig | Self::PrepareFirewall => "b",
            _ => "s",
        }
    }

    pub fn reply_kind(self) -> &'static str {
        match self {
            Self::Stop | Self::SetConfig | Self::PrepareFirewall => "boolean",
            Self::GetStatus => "status",
            Self::GetClients => "clients",
            Self::GetConfig => "string_map",
            Self::GetInterfaces => "interfaces",
            Self::GetCapabilities => "capabilities",
            Self::Start | Self::SwitchBandAndReconnect => "operation",
        }
    }
}

pub fn contract() -> Value {
    json!({
        "schema_version": 1,
        "bus_name": BUS_NAME,
        "object_path": OBJECT_PATH,
        "interface_name": INTERFACE_NAME,
        "methods": Method::ALL.iter().map(|method| json!({
            "name": method.name(),
            "input": method.input_signature(),
            "output": method.output_signature(),
            "action": method.action(),
            "reply": method.reply_kind(),
        })).collect::<Vec<_>>(),
        "signals": [
            {"name": "StatusChanged", "args": [{"name": "status_json", "type": "s", "direction": "out"}]},
            {"name": "ClientsChanged", "args": [{"name": "clients_json", "type": "s", "direction": "out"}]},
            {"name": "UserActionRequired", "args": [{"name": "action_json", "type": "s", "direction": "out"}]},
        ],
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::validate_reply;
    use serde_json::json;

    #[test]
    fn checked_in_contract_matches_rust_definition() {
        let checked_in: Value = serde_json::from_str(CONTRACT_JSON).unwrap();
        assert_eq!(checked_in, contract());
    }

    #[test]
    fn legacy_identity_is_frozen() {
        assert_eq!(BUS_NAME, "io.github.erhanzeyrek.WifiHotspot");
        assert_eq!(OBJECT_PATH, "/io/github/erhanzeyrek/WifiHotspot");
        assert_eq!(INTERFACE_NAME, BUS_NAME);
        assert_eq!(CONTROL_ACTION, format!("{BUS_NAME}.control"));
        assert_eq!(MANAGE_ACTION, format!("{BUS_NAME}.manage"));
    }

    #[test]
    fn every_method_has_one_valid_and_one_invalid_reply_shape() {
        let valid = [
            (
                Method::Start,
                json!({"success": true, "error": null, "status": {"active": false}}),
            ),
            (Method::Stop, json!(true)),
            (
                Method::GetStatus,
                json!({"active": false, "client_count": 0}),
            ),
            (
                Method::GetClients,
                json!([{"hostname": null, "ip": "192.0.2.1", "mac": null}]),
            ),
            (
                Method::GetConfig,
                json!({"SSID": "Demo", "PASSPHRASE": "secret"}),
            ),
            (Method::SetConfig, json!(true)),
            (
                Method::GetInterfaces,
                json!({"wifi_interfaces": ["wlan0"], "all_interfaces": ["eth0", "wlan0"]}),
            ),
            (Method::GetCapabilities, json!({})),
            (
                Method::SwitchBandAndReconnect,
                json!({"success": false, "error": "Unavailable"}),
            ),
            (Method::PrepareFirewall, json!(true)),
        ];
        let invalid = [
            (Method::Start, json!({"success": "true"})),
            (Method::Stop, json!("true")),
            (
                Method::GetStatus,
                json!({"active": false, "client_count": -1}),
            ),
            (Method::GetClients, json!([{"mac": 1}])),
            (Method::GetConfig, json!({"PASSPHRASE": 42})),
            (Method::SetConfig, json!(1)),
            (
                Method::GetInterfaces,
                json!({"wifi_interfaces": [], "all_interfaces": [1]}),
            ),
            (Method::GetCapabilities, json!([])),
            (
                Method::SwitchBandAndReconnect,
                json!({"success": true, "error": 1}),
            ),
            (Method::PrepareFirewall, json!(null)),
        ];
        for (method, value) in valid {
            assert!(validate_reply(method, &value).is_ok(), "{method:?}");
        }
        for (method, value) in invalid {
            assert!(validate_reply(method, &value).is_err(), "{method:?}");
        }
    }
}
