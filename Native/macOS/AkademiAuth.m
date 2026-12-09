// AkademiTrack identity check (macOS).
//
// Usage: AkademiAuth [reason]
//
// Asks the user to confirm their identity with Touch ID or the Mac login
// password (LAPolicyDeviceOwnerAuthentication) before AkademiTrack reveals the
// stored Feide password.
//
// Exit codes: 0 verified, 1 cancelled or failed, 2 not available on this Mac.
// No network or file access.

#import <Foundation/Foundation.h>
#import <LocalAuthentication/LocalAuthentication.h>

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSString *reason = @"Bekreft identitet";
        if (argc > 1 && argv[1][0] != '\0') {
            reason = [NSString stringWithUTF8String:argv[1]] ?: reason;
        }

        LAContext *context = [LAContext new];
        NSError *error = nil;
        if (![context canEvaluatePolicy:LAPolicyDeviceOwnerAuthentication error:&error]) {
            fprintf(stderr, "Authentication not available: %s\n",
                    error ? error.localizedDescription.UTF8String : "unknown");
            return 2;
        }

        __block int exitCode = -1;
        [context evaluatePolicy:LAPolicyDeviceOwnerAuthentication
                localizedReason:reason
                          reply:^(BOOL success, NSError *evalError) {
            if (!success && evalError) {
                fprintf(stderr, "Authentication failed: %s\n", evalError.localizedDescription.UTF8String);
            }
            exitCode = success ? 0 : 1;
        }];

        // Keep the main run loop alive until the reply arrives.
        while (exitCode < 0) {
            [[NSRunLoop mainRunLoop] runMode:NSDefaultRunLoopMode
                                  beforeDate:[NSDate dateWithTimeIntervalSinceNow:0.1]];
        }
        return exitCode;
    }
}
