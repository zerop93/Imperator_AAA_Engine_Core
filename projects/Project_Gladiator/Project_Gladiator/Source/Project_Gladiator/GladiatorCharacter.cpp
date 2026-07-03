#include "GladiatorCharacter.h"
#include "GameFramework/CharacterMovementComponent.h"

AGladiatorCharacter::AGladiatorCharacter()
{
    PrimaryActorTick.bCanEverTick = true;

    if (UCharacterMovementComponent* MoveComp = GetCharacterMovement())
    {
        MoveComp->GroundFriction = 0.45f;
        MoveComp->BrakingFrictionFactor = 0.45f;
        MoveComp->BrakingDecelerationWalking = 0.0f;
    }
}

void AGladiatorCharacter::BeginPlay()
{
    Super::BeginPlay();
}

void AGladiatorCharacter::Tick(float DeltaTime)
{
    Super::Tick(DeltaTime);

    if (HeavyGearMassLbs >= 40.2f)
    {
        ExhaustionTimer = FMath::Max(0.0f, ExhaustionTimer - DeltaTime);
    }
}

void AGladiatorCharacter::SetInputStickVector(FVector2D StickVector)
{
    RawStickVector = StickVector;

    if (RawStickVector.IsNearlyZero())
    {
        return;
    }

    UnclampedInputAngleDegrees =
        FMath::RadiansToDegrees(FMath::Atan2(RawStickVector.Y, RawStickVector.X));

    if (UnclampedInputAngleDegrees < 0.0f)
    {
        UnclampedInputAngleDegrees += 360.0f;
    }

    SetActorRotation(FRotator(0.0f, UnclampedInputAngleDegrees, 0.0f));
    AddMovementInput(GetActorForwardVector(), RawStickVector.Size());
}

void AGladiatorCharacter::ApplyLimbDamage(EGladiatorLimb Limb, float IncomingImpactForce, bool bSecutorHeavyHelmActive)
{
    float HealthDamage = IncomingImpactForce;

    if (Limb == EGladiatorLimb::Head && bSecutorHeavyHelmActive)
    {
        StaminaPool = FMath::Max(0.0f, StaminaPool - IncomingImpactForce * 0.60f);
        HealthDamage = IncomingImpactForce * 0.40f;
    }

    switch (Limb)
    {
        case EGladiatorLimb::Head:
            CoreHealth -= HealthDamage * 2.5f;
            break;
        case EGladiatorLimb::Chest:
            CoreHealth -= HealthDamage;
            break;
        case EGladiatorLimb::Arms:
            CoreHealth -= HealthDamage * 0.75f;
            break;
        case EGladiatorLimb::Legs:
            CoreHealth -= HealthDamage * 0.65f;
            break;
    }

    ExhaustionTimer = FMath::Max(0.0f, ExhaustionTimer - 0.35f);
    CheckRefereeClimax();
}

void AGladiatorCharacter::CheckRefereeClimax()
{
    if (CoreHealth > 0.0f)
    {
        return;
    }

    GetCharacterMovement()->DisableMovement();

    if (PopularityPercent >= 70.0f)
    {
        TriggerMercyLiveState();
    }
    else
    {
        TriggerExecutionState();
    }
}

void AGladiatorCharacter::TriggerMercyLiveState()
{
    UE_LOG(LogTemp, Warning, TEXT("LIVE: Thumbs-Up Mercy triggered. Gold multiplier: 2.5x"));
}

void AGladiatorCharacter::TriggerExecutionState()
{
    UE_LOG(LogTemp, Warning, TEXT("EXECUTION: Thumbs-Down Execution triggered."));
}
