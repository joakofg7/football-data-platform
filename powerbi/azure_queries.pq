// Examples: create separate queries with the listed names.
// Account and Generation are shared text parameters; LoadAzureCsv is a separate function.
// Locale en-US is intentional: source decimal values use a dot.
//
// dim_match
let
    Raw = LoadAzureCsv(Account, Generation, "dim_match.csv"),
    Typed = Table.TransformColumnTypes(Raw, {{"match_id", Int64.Type}, {"competition", type text},
        {"season", type text}, {"match_date", type date}, {"stage", type text},
        {"home_team_id", Int64.Type}, {"away_team_id", Int64.Type},
        {"home_score", Int64.Type}, {"away_score", Int64.Type}}, "en-US")
in
    Typed

// dim_team
let
    Raw = LoadAzureCsv(Account, Generation, "dim_team.csv")
in
    Table.TransformColumnTypes(Raw, {{"team_id", Int64.Type}, {"team_name", type text}}, "en-US")

// dim_player
let
    Raw = LoadAzureCsv(Account, Generation, "dim_player.csv")
in
    Table.TransformColumnTypes(Raw, {{"player_id", Int64.Type}, {"player_name", type text}}, "en-US")

// fact_team_match
let
    Raw = LoadAzureCsv(Account, Generation, "fact_team_match.csv")
in
    Table.TransformColumnTypes(Raw, {{"match_id", Int64.Type}, {"team_id", Int64.Type},
        {"side", type text}, {"opponent_team_id", Int64.Type}, {"goals", Int64.Type},
        {"goals_against", Int64.Type}, {"events", Int64.Type}, {"passes_attempted", Int64.Type},
        {"passes_completed", Int64.Type}, {"shots", Int64.Type}, {"xg", type number},
        {"shot_goals", Int64.Type}, {"own_goals_for", Int64.Type},
        {"own_goals_against", Int64.Type}, {"pressures", Int64.Type}, {"carries", Int64.Type}}, "en-US")

// fact_player_match
let
    Raw = LoadAzureCsv(Account, Generation, "fact_player_match.csv")
in
    Table.TransformColumnTypes(Raw, {{"match_id", Int64.Type}, {"team_id", Int64.Type},
        {"player_id", Int64.Type}, {"events", Int64.Type}, {"passes_attempted", Int64.Type},
        {"passes_completed", Int64.Type}, {"shots", Int64.Type}, {"xg", type number},
        {"shot_goals", Int64.Type}, {"pressures", Int64.Type}, {"carries", Int64.Type}}, "en-US")
