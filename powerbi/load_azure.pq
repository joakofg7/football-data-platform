// Create a blank query named LoadAzureCsv. Set credentials to Organizational account.
// Account and Generation are Power Query text parameters, not secrets.
// Keep Generation fixed across every query for a consistent multi-table refresh.
// This template has NOT yet been evaluated in Power BI Desktop or Service.
(Account as text, Generation as text, FileName as text) as table =>
let
    Allowed = {"dim_team.csv", "dim_player.csv", "dim_match.csv", "dim_event_type.csv",
        "bridge_match_player.csv", "fact_team_match.csv", "fact_player_match.csv",
        "source_file.csv", "partition_state.csv", "match_state.csv"},
    Checked = if List.Contains(Allowed, FileName) and Text.Length(Generation) = 32
        and Text.Select(Generation, {"0".."9","a".."f"}) = Generation
        and Text.Length(Account) >= 3 and Text.Length(Account) <= 24
        and Text.Select(Account, {"0".."9","a".."z"}) = Account
        then "https://" & Account & ".blob.core.windows.net/fdp-bi/generations/" & Generation & "/" & FileName
        else error "Invalid cloud CSV parameters",
    Raw = Csv.Document(AzureStorage.BlobContents(Checked), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Headers = Table.PromoteHeaders(Raw, [PromoteAllScalars=true])
in
    Headers
